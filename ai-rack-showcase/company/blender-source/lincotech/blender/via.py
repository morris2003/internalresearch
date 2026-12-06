"""Stage 9: the same vacuum technology on a panel-level substrate - one laser-drilled blind via in
cross-section (illustration, no size numbers; layer thickness exaggerated by orders of magnitude).

Block (cut through the via axis, the section plane is y = 0, the block lies at y >= 0):
    lower dielectric, copper pad on it, upper dielectric (ABF-like: dark green resin with light
    SiO2 filler, shown as sliced spheres on every face), a tapered blind via down to the pad.
Sequence (frame numbers in T):
    (a) a dark oxide film on the pad at the via bottom, filler spheres sticking out of the wall
    (b) a soft violet-blue plasma fills the via, a few ions fall in: the oxide thins away and the
        protruding filler is trimmed flush (a cutter = the hole, shrinking back to the wall)
    (c) titanium, then copper seed: continuous films over the top surface, the wall and the bottom
        (solids of revolution, rebuilt per frame from the thickness), a few atom streaks fall in
    (d) brief: electroplated copper fills the via from the bottom (paler: not a Lincotech step)

Everything is a function of the frame number (via.animate), so any frame renders on its own.
Objects live far from the line and the hero (VIA_O) in the collections VIA, VIA_LIGHTS, VIA_FX.
"""
import math
import random

import bpy
import bmesh
from mathutils import Vector

import common as cm
from common import box_minmax, mat_pbr

VIA_O = Vector((80.0, 0.0, 0.0))
W, D = 0.95, 0.80              # block half width (x) and depth (y, back from the section plane)
Z_LO = -0.24                   # bottom of the lower dielectric
PAD_HW, PAD_T = 0.56, 0.085    # copper pad half width and thickness (pad top = via bottom)
ZB = PAD_T
ZT = ZB + 0.50                 # top of the upper dielectric
RT, RB = 0.36, 0.25            # via radius at the top and at the bottom
OXIDE = 0.034
TRIM_P0, TRIM_P1 = 0.045, 0.0015   # trimming cutter: inset from the wall before / after (into the hole)
# film thickness (top surface, wall, bottom): sputtered films are thinner inside the via
TI = (0.024, 0.014, 0.018)
CU = (0.060, 0.034, 0.045)
R_MAX = 1.5                    # revolved films reach past the block corners, then are clipped
SEGS = 96

# timeline (stage 9)
T = {
    'dissolve': (180, 189),
    'plasma': (192, 195, 200, 203.5),    # glow up .. down
    'oxide': (194.5, 200.5),
    'filler': (195.0, 201.0),
    'ti': (202.0, 206.0),
    'cu': (205.5, 210.5),
    'fill': (211.5, 217.0),
}
END = 219

VIA_C = VIA_O + Vector((0.0, 0.2, 0.30))
VIA_KEYS = [
    (180, tuple(VIA_O + Vector((-0.12, 0.32, 0.14))), -36.0, 26.0, 4.6, 40.0),
    (192, tuple(VIA_O + Vector((-0.1, 0.20, 0.25))), -27.0, 21.0, 3.05, 40.0),
    (201, tuple(VIA_O + Vector((-0.08, 0.17, 0.28))), -24.5, 20.0, 2.95, 40.0),
    (211, tuple(VIA_O + Vector((-0.06, 0.17, 0.28))), -23.0, 20.0, 2.9, 40.0),
    (219, tuple(VIA_O + Vector((-0.1, 0.24, 0.22))), -27.0, 22.0, 3.35, 40.0),
]


class Via:
    pass


# ------------------------------------------------------------------ geometry helpers
def wall_r(z):
    return RB + (RT - RB) * (z - ZB) / (ZT - ZB)


def _wall_normal():
    """Unit normal of the via wall in the (r, z) half plane, pointing into the hole."""
    dr, dz = RB - RT, ZB - ZT                  # down the wall
    n = Vector((dz, -dr))                      # rotate -90 deg
    return n.normalized()


def revolve_bm(bm, prof, segs, th0=0.0, th1=math.pi):
    """Add a closed solid of revolution to bm: prof is a closed polygon [(r, z)] in the half plane
    r >= 0, revolved about z from th0 to th1 and capped at both ends. Points on the axis (r = 0)
    are shared, so the solid is manifold."""
    n = len(prof)
    axis = {}
    rings = []
    for k in range(segs + 1):
        th = th0 + (th1 - th0) * k / segs
        c, s = math.cos(th), math.sin(th)
        ring = []
        for i, (r, z) in enumerate(prof):
            if r <= 1e-9:
                if i not in axis:
                    axis[i] = bm.verts.new((0.0, 0.0, z))
                ring.append(axis[i])
            else:
                ring.append(bm.verts.new((r * c, r * s, z)))
        rings.append(ring)
    faces = []
    for k in range(segs):
        A, B = rings[k], rings[k + 1]
        for i in range(n):
            j = (i + 1) % n
            q = []
            for v in (A[i], A[j], B[j], B[i]):
                if v not in q:
                    q.append(v)
            if len(q) >= 3:
                faces.append(bm.faces.new(q))
    faces.append(bm.faces.new(rings[0]))
    faces.append(bm.faces.new(list(reversed(rings[-1]))))
    return faces


def revolve_object(name, prof, mat, coll, segs=SEGS, smooth=True):
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    ob.location = VIA_O
    set_revolve(ob, prof, segs, smooth)
    return ob


def set_revolve(ob, prof, segs=SEGS, smooth=True):
    bm = bmesh.new()
    revolve_bm(bm, prof, segs)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = ob.data
    me.clear_geometry()
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = smooth
    if smooth:
        me.set_sharp_from_angle(angle=math.radians(35))
    me.update()


def offset_profile(pts, thick):
    """Offset an open polyline [(r, z)] by thick[i] along the right normal of segment i (for SURF:
    up on the top and the bottom, into the hole on the wall); mitred corners."""
    lines = []
    for i in range(len(pts) - 1):
        a, b = Vector(pts[i]), Vector(pts[i + 1])
        d = (b - a).normalized()
        nrm = Vector((d.y, -d.x))
        lines.append((a + nrm * thick[i], d))
    out = [lines[0][0]]
    for (p0, d0), (p1, d1) in zip(lines, lines[1:]):
        den = d0.x * d1.y - d0.y * d1.x
        if abs(den) < 1e-9:
            out.append(p1)
            continue
        t = ((p1.x - p0.x) * d1.y - (p1.y - p0.y) * d1.x) / den
        out.append(p0 + d0 * t)
    pl, dl = lines[-1]
    out.append(pl + dl * ((Vector(pts[-1]) - pl).dot(dl)))
    return [tuple(p) for p in out]


# substrate surface profile, from the outer edge of the top surface to the axis at the bottom.
# Walking this way the right normal points up on the top, into the hole on the wall, up at the bottom.
SURF = [(R_MAX, ZT), (RT, ZT), (RB, ZB), (0.0, ZB)]


def layer_prof(t_in, t_out):
    """Closed (r, z) polygon of a film between offsets t_in and t_out (each (top, wall, bottom))."""
    inner = offset_profile(SURF, t_in)
    outer = offset_profile(SURF, t_out)
    inner[-1] = (0.0, inner[-1][1])
    outer[-1] = (0.0, outer[-1][1])
    return inner + list(reversed(outer))


def scaled(t, g):
    return tuple(x * g for x in t)


def added(a, b):
    return tuple(x + y for x, y in zip(a, b))


def fill_prof(level):
    """Electroplated copper: everything above the Cu seed surface up to the level (bottom-up fill,
    then a thin overburden over the top)."""
    s = offset_profile(SURF, added(TI, CU))
    s[-1] = (0.0, s[-1][1])
    # s: (R_MAX, zt), (r_rim, zt), (r_bot, zb), (0, zb)  -> walk from the axis outward
    pts = list(reversed(s))
    out = [pts[0]]
    for a, b in zip(pts, pts[1:]):
        if b[1] <= level + 1e-9:
            out.append(b)
            continue
        if a[1] < level:
            u = (level - a[1]) / (b[1] - a[1])
            out.append((a[0] + (b[0] - a[0]) * u, level))
        break
    else:
        out.append((out[-1][0], level))
    if out[-1][1] < level - 1e-9:
        out.append((out[-1][0], level))
    out.append((0.0, level))
    return out


# ------------------------------------------------------------------ materials
def section_factor(N, L):
    """1 on faces of the section plane (normal -y), 0 elsewhere."""
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Normal'], sep.inputs[0])
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -0.75
    mr.inputs['From Max'].default_value = -0.95
    L.new(sep.outputs['Y'], mr.inputs['Value'])
    return mr.outputs['Result']


def metal_shader(N, L, color, rough, metal=1.0, sec_metal=0.5, sec_rough=0.4, sec_color=None, rough_var=0.03):
    """Metal that reads in a dark studio: polished where it reflects lights, satin (base colour
    visible) on the section faces, so every layer of the stack shows its colour on the cut."""
    p = cm.principled(N, color, metal=metal, rough=rough)
    if rough_var:
        cm.noise_rough(N, L, p, rough, rough_var, 30.0)
    q = cm.principled(N, sec_color or color, metal=sec_metal, rough=sec_rough, spec=0.5)
    mix = N.new('ShaderNodeMixShader')
    L.new(section_factor(N, L), mix.inputs['Fac'])
    L.new(p.outputs[0], mix.inputs[1])
    L.new(q.outputs[0], mix.inputs[2])
    return mix.outputs[0]


def mat_metal(name, color, rough, metal=1.0, **kw):
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    L.new(metal_shader(N, L, color, rough, metal, **kw), out.inputs['Surface'])
    return m


def mat_filler(name, color, sec_color):
    """Filler sphere; its flat face on the section plane takes the colour of the sliced filler in
    the resin texture, so a trimmed sphere on the section reads like any other filler grain."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = cm.principled(N, color, rough=0.3, spec=0.5)
    q = cm.principled(N, sec_color, rough=0.5, spec=0.3)
    mix = N.new('ShaderNodeMixShader')
    L.new(section_factor(N, L), mix.inputs['Fac'])
    L.new(p.outputs[0], mix.inputs[1])
    L.new(q.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def mat_dielectric(name, base, filler, scale=36.0):
    """ABF-like resin: base colour with light SiO2 filler, a 3D Voronoi so every face (top, via
    wall, section) shows sliced spheres of different sizes."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = cm.principled(N, base, rough=0.62, spec=0.28)
    geo = N.new('ShaderNodeNewGeometry')
    sub = N.new('ShaderNodeVectorMath')
    sub.operation = 'SUBTRACT'
    sub.inputs[1].default_value = tuple(VIA_O)
    L.new(geo.outputs['Position'], sub.inputs[0])
    vo = N.new('ShaderNodeTexVoronoi')
    vo.voronoi_dimensions = '3D'
    vo.feature = 'F1'
    vo.inputs['Scale'].default_value = scale
    vo.inputs['Randomness'].default_value = 0.9
    L.new(sub.outputs[0], vo.inputs['Vector'])
    sep = N.new('ShaderNodeSeparateColor')
    L.new(vo.outputs['Color'], sep.inputs[0])
    rad = cm.mnode(N, L, 'ADD', cm.mnode(N, L, 'MULTIPLY', cm.mnode(N, L, 'POWER', sep.outputs[0], 2.0), 0.3), 0.1)
    rad = cm.mnode(N, L, 'MULTIPLY', rad, cm.mnode(N, L, 'GREATER_THAN', sep.outputs[1], 0.45))
    edge = cm.mnode(N, L, 'SUBTRACT', rad, vo.outputs['Distance'])
    dot = cm.mnode(N, L, 'DIVIDE', edge, 0.04, clamp_=True)
    mix = N.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.inputs['A'].default_value = (*base, 1)
    mix.inputs['B'].default_value = (*filler, 1)
    L.new(dot, mix.inputs['Factor'])
    L.new(mix.outputs['Result'], p.inputs['Base Color'])
    rr = cm.mnode(N, L, 'SUBTRACT', 0.62, cm.mnode(N, L, 'MULTIPLY', dot, 0.25))
    L.new(rr, p.inputs['Roughness'])
    L.new(p.outputs['BSDF'], out.inputs['Surface'])
    return m


def mat_film(name, color, rough, metal=1.0, **kw):
    """Deposited film whose coverage (CTRL_cov 0..1) sweeps from the top surface down the via wall
    to the bottom: the film reads as arriving from above."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    sh = metal_shader(N, L, color, rough, metal, **kw)
    cov = cm.ctrl(nt, 'CTRL_cov', 1.0)
    alpha = cm.ctrl(nt, 'CTRL_alpha', 1.0)
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Position'], sep.inputs[0])
    depth = cm.mnode(N, L, 'DIVIDE', cm.mnode(N, L, 'SUBTRACT', VIA_O.z + ZT + 0.02, sep.outputs['Z']), ZT - ZB + 0.08)
    s = 0.3
    front = cm.mnode(N, L, 'SUBTRACT', cm.mnode(N, L, 'MULTIPLY', cov, 1.0 + s), depth)
    mask = cm.mnode(N, L, 'DIVIDE', front, s, clamp_=True)
    mask = cm.mnode(N, L, 'MULTIPLY', mask, alpha, clamp_=True)
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mask, mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(sh, mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def mat_plasma_volume(name, color, strength):
    """Emission-only volume (the via is always backed by opaque walls, so no alpha issue)."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = cm.ctrl(nt, 'CTRL_level', 1.0)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Position'], sep.inputs[0])
    # a little denser toward the bottom of the via (where the ions do their work)
    h = cm.mnode(N, L, 'DIVIDE', cm.mnode(N, L, 'SUBTRACT', sep.outputs['Z'], VIA_O.z + ZB), ZT - ZB, clamp_=True)
    g = cm.mnode(N, L, 'SUBTRACT', 1.0, cm.mnode(N, L, 'MULTIPLY', h, 0.55))
    L.new(cm.mnode(N, L, 'MULTIPLY', cm.mnode(N, L, 'MULTIPLY', g, lvl), strength), em.inputs['Strength'])
    L.new(em.outputs[0], out.inputs['Volume'])
    return m


# ------------------------------------------------------------------ build
def build(scene):
    v = Via()
    cv = cm.collection('VIA')
    cl = cm.collection('VIA_LIGHTS')
    cfx = cm.collection('VIA_FX')
    O = VIA_O
    M = v.M = {}
    CU_SEC = (0.78, 0.33, 0.15)
    M['abf'] = mat_dielectric('ABF resin', (0.022, 0.046, 0.036), (0.21, 0.25, 0.24))
    M['pad'] = mat_metal('Via pad copper', (0.93, 0.56, 0.40), 0.3, metal=0.8, sec_color=CU_SEC)
    M['oxide'] = mat_pbr('Pad oxide', (0.05, 0.022, 0.016), metal=0.3, rough=0.38, spec=0.5)
    M['filler'] = mat_filler('SiO2 filler', (0.70, 0.74, 0.73), (0.15, 0.18, 0.17))
    M['ti'] = mat_film('Film Ti', (0.56, 0.58, 0.62), 0.3, sec_color=(0.52, 0.55, 0.60), rough_var=0.012)
    M['cu'] = mat_film('Film Cu seed', (0.95, 0.56, 0.38), 0.28, sec_color=CU_SEC, rough_var=0.012)
    M['plate'] = mat_film('Plated Cu', (0.74, 0.40, 0.25), 0.5, metal=0.75, rough_var=0.0,
                          sec_color=(0.60, 0.25, 0.11), sec_metal=0.5, sec_rough=0.45)
    M['plasma'] = mat_plasma_volume('Via plasma', (0.36, 0.32, 1.0), 3.2)

    # dielectric block (both layers, the pad is embedded) minus the via cone
    blk = box_minmax('via_block', O + Vector((-W, 0.0, Z_LO)), O + Vector((W, D, ZT)), M['abf'], cv)
    z0, z1 = ZB - 0.012, ZT + 0.06
    cut = cm.cyl('via_cutter', wall_r(z0), z1 - z0, O + Vector((0, 0, (z0 + z1) / 2)), 'Z', None, cv,
                 verts=SEGS * 2, r2=wall_r(z1))
    md = blk.modifiers.new('via', 'BOOLEAN')
    md.operation = 'DIFFERENCE'
    md.solver = 'EXACT'
    md.object = cut
    cm.apply_mods(blk)
    bpy.data.objects.remove(cut)
    for p in blk.data.polygons:
        p.use_smooth = True
    blk.data.set_sharp_from_angle(angle=math.radians(30))
    v.block = blk
    # copper pad (front face a hair in front of the section so it never z-fights)
    v.pad = box_minmax('via_pad', O + Vector((-PAD_HW, -0.0008, 0.0)), O + Vector((PAD_HW, 0.62, PAD_T)),
                       M['pad'], cv)
    # oxide film on the pad at the via bottom; its base sits inside the pad, so thinning it
    # (scale z) sinks it below the pad top
    base = ZB - 0.004
    v.oxide = revolve_object('via_oxide', [(0.0, 0.0), (RB - 0.004, 0.0), (RB - 0.002, OXIDE + 0.004),
                                           (0.0, OXIDE + 0.004)], M['oxide'], cv)
    v.oxide.location = O + Vector((0, 0, base))
    # filler spheres sticking out of the via wall, trimmed flush by one shared cutter (a frustum
    # inset from the wall, rebuilt per frame) - each sphere keeps a flat face flush with the wall
    v.trim = bpy.data.objects.new('via_trim', bpy.data.meshes.new('via_trim'))
    cv.objects.link(v.trim)
    v.trim.location = O
    v.trim.hide_render = v.trim.hide_viewport = True
    set_trim(v, TRIM_P0)
    _fillers(v, cv)
    # films: Ti, Cu seed, electroplated Cu (rebuilt per frame), clipped to the block footprint
    clip = box_minmax('via_clip', O + Vector((-W, -0.05, -1.0)), O + Vector((W, D, 2.0)), None, cv)
    clip.hide_render = clip.hide_viewport = True
    v.clip = clip
    v.films = {}
    for nm in ('ti', 'cu', 'plate'):
        ob = revolve_object('via_' + nm, layer_prof((0, 0, 0), (0.01, 0.01, 0.01)), M[nm], cv)
        md = ob.modifiers.new('clip', 'BOOLEAN')
        md.operation = 'INTERSECT'
        md.solver = 'EXACT'
        md.object = clip
        ob.hide_render = True
        v.films[nm] = ob
    # plasma: an emission volume filling the via, a few ions falling in
    v.plasma = revolve_object('via_plasma', [(0.0, ZB + 0.006), (RB - 0.012, ZB + 0.006), (RT - 0.012, ZT - 0.004),
                                             (0.0, ZT - 0.004)], M['plasma'], cfx, segs=64)
    v.plasma.visible_shadow = False
    _floor(v, cv)
    _lights(v, cl)
    _fx(v, cfx)
    return v


def _fillers(v, coll):
    """Spheres on the back half of the wall and half-spheres on the two section edges, each partly
    sticking out into the hole; a BOOLEAN with the shared trimming cutter (set_trim) cuts them flush."""
    v.fillers = []
    rnd = random.Random(77)
    specs = []
    # back wall: a loose, even-looking scatter (jittered grid in z and angle)
    rows = [ZB + 0.08 + k * 0.1 for k in range(4)]
    for zi, z in enumerate(rows):
        for ai in range(4):
            th = 0.45 + (math.pi - 0.9) * (ai + 0.5 + 0.3 * rnd.uniform(-1, 1)) / 4
            zz = z + rnd.uniform(-0.025, 0.025)
            R = rnd.uniform(0.022, 0.032)
            specs.append((th, zz, R, rnd.uniform(0.0, 0.45) * R, False))
    # near the two section edges, so the wall profile shows bumps too. (Half-spheres cut by the
    # section plane were tried - half=True below still supports them - but once trimmed they left
    # large discs on the section face that read as beads beside the film; dropped.)
    for th in (0.28, math.pi - 0.28):
        for z in (ZB + 0.12 + rnd.uniform(-0.02, 0.02), ZB + 0.3 + rnd.uniform(-0.02, 0.02)):
            R = rnd.uniform(0.02, 0.026)
            specs.append((th, z, R, rnd.uniform(0.05, 0.3) * R, False))
    for k, (th, z, R, d0, half) in enumerate(specs):
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=12, radius=R)
        if half:
            # keep the half toward the back (+y in the object frame), cap the cut
            res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], plane_co=(0, 0, 0),
                                         plane_no=(0, 1, 0), clear_inner=True)
            bmesh.ops.holes_fill(bm, edges=[e for e in bm.edges if e.is_boundary], sides=0)
        me = bpy.data.meshes.new('via_filler%d' % k)
        bm.to_mesh(me)
        bm.free()
        for p in me.polygons:
            p.use_smooth = True
        ob = bpy.data.objects.new(me.name, me)
        coll.objects.link(ob)
        me.materials.append(v.M['filler'])
        if half:
            me.set_sharp_from_angle(angle=math.radians(60))
        # radial direction at angle th (in the xy plane)
        rad = Vector((math.cos(th), math.sin(th), 0.0))
        spec = (ob, th, z, R, d0, rad, half)
        ob.location = filler_pos(spec, 0.0)
        md = ob.modifiers.new('trim', 'BOOLEAN')
        md.operation = 'DIFFERENCE'
        md.solver = 'EXACT'
        md.object = v.trim
        v.fillers.append(spec)


def set_trim(v, p, segs=72):
    """Cutter = the via hole shrunk by p (p > 0: inside the hole), from below the bottom to above the top."""
    z0, z1 = ZB - 0.05, ZT + 0.05
    bm = bmesh.new()
    rings = []
    for z in (z0, z1):
        r = wall_r(z) - p
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * k / segs), r * math.sin(2 * math.pi * k / segs), z))
                      for k in range(segs)])
    for k in range(segs):
        j = (k + 1) % segs
        bm.faces.new((rings[0][k], rings[0][j], rings[1][j], rings[1][k]))
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = v.trim.data
    me.clear_geometry()
    bm.to_mesh(me)
    bm.free()
    me.update()


def filler_pos(spec, trim):
    ob, th, z, R, d0, rad, half = spec
    nrm = _wall_normal()                       # (r, z) into the hole
    out = Vector((-nrm.x, -nrm.y))             # into the resin
    d = d0 + (R - d0 + 0.006) * trim           # depth of the centre behind the wall
    r = wall_r(z) + out.x * d
    zz = z + out.y * d
    p = VIA_O + rad * r + Vector((0, 0, zz))
    if half:
        p.y = VIA_O.y - 0.0006
    return p


def _floor(v, coll):
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=6.0)
    me = bpy.data.meshes.new('via_floor')
    bm.to_mesh(me)
    bm.free()
    fl = bpy.data.objects.new('via_floor', me)
    coll.objects.link(fl)
    fl.location = VIA_O + Vector((0, 0, Z_LO - 0.001))
    fl.is_shadow_catcher = True
    for attr in ('visible_glossy', 'visible_diffuse', 'visible_transmission', 'visible_volume_scatter'):
        setattr(fl, attr, False)
    me.materials.append(mat_pbr('Via floor', (0.5, 0.5, 0.5), rough=0.9))
    v.floor = fl


def _lights(v, coll):
    O = VIA_O
    t = O + Vector((0.0, 0.25, 0.2))
    v.lights = {
        'key': cm.area_light('VKey', O + Vector((-3.6, -3.4, 3.6)), t, 2.8, 2.0, 200.0, cm.WARM, coll, spread=120),
        'fill': cm.area_light('VFill', O + Vector((3.8, -3.0, 1.4)), t, 2.6, 1.8, 45.0, (0.93, 0.96, 1.0), coll,
                              spread=140),
        'top': cm.area_light('VTop', O + Vector((0.8, 1.2, 4.2)), t, 3.4, 1.4, 30.0, (1, 1, 1), coll, spread=100),
        'section': cm.area_light('VSection', O + Vector((-1.4, -3.0, 0.9)), O + Vector((0, 0, 0.2)), 2.4, 1.2, 70.0,
                                 (1.0, 0.98, 0.96), coll, spread=110),
        # rims low and to the sides: they draw the silhouette edges without mirroring in the top
        'cyan': cm.area_light('VRimCyan', O + Vector((-3.6, 2.6, 0.9)), t, 0.7, 2.2, 160.0, cm.ACCENT_CYAN, coll,
                              spread=70),
        'violet': cm.area_light('VRimViolet', O + Vector((3.9, 1.9, 0.8)), t, 0.7, 2.2, 200.0, cm.ACCENT_VIOLET, coll,
                                spread=70),
        'plasma': cm.point_light('VPlasma', O + Vector((0.0, 0.12, ZB + 0.16)), 0.0, (0.5, 0.45, 1.0), coll,
                                 radius=0.12),
        'depo': cm.area_light('VDepo', O + Vector((0.0, 0.3, ZT + 1.6)), O + Vector((0, 0.3, ZT)), 1.6, 1.2, 0.0,
                              (0.95, 0.93, 1.0), coll, spread=110),
        # a broad soft source behind / above the block, seen only in reflections of the metal top
        'sheen': cm.area_light('VSheen', O + Vector((1.5, 3.8, 1.75)), O + Vector((0, 0.3, ZT)), 5.0, 1.4, 16.0,
                               (1.0, 0.99, 0.97), coll, spread=90, diffuse=False),
    }
    metals = bpy.data.collections.new('ViaMetals')
    for ob in [v.pad] + list(v.films.values()):
        metals.objects.link(ob)
    for co in metals.collection_objects:
        co.light_linking.link_state = 'INCLUDE'
    v.lights['sheen'].light_linking.receiver_collection = metals
    # the floor (shadow catcher) only takes the soft overhead light: one calm contact shadow
    nf = bpy.data.collections.new('NotViaFloor')
    nf.objects.link(v.floor)
    for co in nf.collection_objects:
        co.light_linking.link_state = 'EXCLUDE'
    for k, l in v.lights.items():
        if k != 'top':
            l.light_linking.receiver_collection = nf


# ------------------------------------------------------------------ particles
N_IONS, N_ATOMS = 14, 30


def _fx(v, coll):
    import particles as pt
    v.ion_m = pt.mat_streak('Via ions', (0.42, 0.24, 1.0), 5.0, core=(0.62, 0.48, 1.0))
    v.ti_m = pt.mat_streak('Via Ti atoms', (0.55, 0.66, 1.0), 6.0, core=(0.92, 0.95, 1.0))
    v.cu_m = pt.mat_streak('Via Cu atoms', (1.0, 0.45, 0.18), 7.0, core=(1.0, 0.74, 0.48))
    v.ions = pt.streak_object('via_ions', v.ion_m, coll)
    v.ti_atoms = pt.streak_object('via_ti_atoms', v.ti_m, coll)
    v.cu_atoms = pt.streak_object('via_cu_atoms', v.cu_m, coll)
    O = VIA_O
    v.ion_p = []
    for i in range(N_IONS):
        rnd = random.Random(7100 + i)
        th = rnd.uniform(0.2, math.pi - 0.2)
        r = rnd.uniform(0.0, RB - 0.04)
        p1 = O + Vector((r * math.cos(th), r * math.sin(th), ZB + 0.01))
        p0 = Vector((p1.x, p1.y, O.z + ZT + 0.12))
        T_ = rnd.uniform(3.2, 4.6)
        v.ion_p.append((p0, p1, T_, rnd.uniform(0, T_), rnd.uniform(0.8, 1.2)))
    v.atom_p = []
    for i in range(N_ATOMS):
        rnd = random.Random(7300 + i)
        u = rnd.random()
        if u < 0.45:      # into the via: wall or bottom
            th = rnd.uniform(0.25, math.pi - 0.25)
            if rnd.random() < 0.5:
                z = rnd.uniform(ZB + 0.05, ZT - 0.05)
                r = wall_r(z) - 0.02
            else:
                z, r = ZB + 0.02, rnd.uniform(0.0, RB - 0.03)
        else:             # the top surface around the via
            while True:
                x, y = rnd.uniform(-W + 0.1, W - 0.1), rnd.uniform(0.05, D - 0.1)
                if math.hypot(x, y) > RT + 0.06:
                    break
            r, th, z = math.hypot(x, y), math.atan2(y, x), ZT + 0.03
        p1 = O + Vector((r * math.cos(th), r * math.sin(th), z))
        p0 = p1 + Vector((rnd.gauss(0, 0.07), rnd.gauss(0, 0.05), 0.48 + rnd.uniform(0, 0.14)))
        T_ = rnd.uniform(4.0, 6.0)
        v.atom_p.append((p0, p1, T_, rnd.uniform(0, T_), rnd.uniform(0.8, 1.2)))


def _streaks(params, f, f_on, accel=False, length=0.16, radius=0.0075):
    import particles as pt
    st = []
    for (p0, p1, T_, ph, s) in params:
        age = pt.life(0, f, f_on, T_, ph)
        if age is None:
            continue
        a = age * age if accel else age
        e = pt.envelope(age, 0.15, 0.08)
        d = p1 - p0
        st.append((p0 + d * a, d.normalized(), length * s * e * ((0.4 + age) if accel else 1.0), radius * s * e))
    return st


# ------------------------------------------------------------------ animation
def levels(f):
    pl = cm.bump(f, *T['plasma'])
    ti_fx = cm.bump(f, T['ti'][0] - 1.0, T['ti'][0] + 0.5, T['ti'][1] - 1.0, T['ti'][1] + 0.5)
    cu_fx = cm.bump(f, T['cu'][0] - 1.0, T['cu'][0] + 0.5, T['cu'][1] - 1.0, T['cu'][1] + 0.5)
    return pl, ti_fx, cu_fx


def animate(v, f):
    import particles as pt
    # oxide thins away (sinks below the pad top), filler is trimmed flush
    ox = 1.0 - cm.ramp(f, *T['oxide'])
    v.oxide.scale = (1.0, 1.0, max(ox, 0.001))
    v.oxide.hide_render = ox < 0.02
    tr = cm.ramp(f, *T['filler'])
    set_trim(v, cm.lerp(TRIM_P0, TRIM_P1, tr))
    # films
    g_ti = cm.ramp(f, *T['ti'])
    g_cu = cm.ramp(f, *T['cu'])
    ti, cu = scaled(TI, g_ti), scaled(CU, g_cu)
    for nm, g, t_in, t_out, (a, b) in (('ti', g_ti, (0, 0, 0), ti, T['ti']),
                                         ('cu', g_cu, TI, added(TI, cu), T['cu'])):
        ob = v.films[nm]
        ob.hide_render = g < 0.02
        if not ob.hide_render:
            set_revolve(ob, layer_prof(t_in, t_out))
        cm.set_ctrl(v.M[nm], 'CTRL_cov', cm.ramp(f, a, a + 0.65 * (b - a)))
    g_fill = cm.ramp(f, *T['fill'])
    ob = v.films['plate']
    ob.hide_render = g_fill < 0.01
    if not ob.hide_render:
        z_seed = ZB + TI[2] + CU[2]
        set_revolve(ob, fill_prof(cm.lerp(z_seed + 0.004, ZT + TI[0] + CU[0] + 0.014, g_fill)))
    cm.set_ctrl(v.M['plate'], 'CTRL_cov', 1.0)
    # plasma, ions, atoms
    pl, ti_fx, cu_fx = levels(f)
    cm.set_ctrl(v.M['plasma'], 'CTRL_level', pl)
    v.plasma.hide_render = pl < 0.003
    v.lights['plasma'].data.energy = 5.0 * pl
    cm.set_ctrl(v.ion_m, 'CTRL_level', pl)
    cm.set_ctrl(v.ti_m, 'CTRL_level', ti_fx)
    cm.set_ctrl(v.cu_m, 'CTRL_level', cu_fx)
    v.ions.hide_render = pl < 0.003
    v.ti_atoms.hide_render = ti_fx < 0.003
    v.cu_atoms.hide_render = cu_fx < 0.003
    pt.write_streaks(v.ions, _streaks(v.ion_p, f, T['plasma'][0] - 0.5, accel=True, length=0.15, radius=0.0065)
                     if pl >= 0.003 else [])
    pt.write_streaks(v.ti_atoms, _streaks(v.atom_p, f, T['ti'][0] - 1.5, length=0.12) if ti_fx >= 0.003 else [])
    pt.write_streaks(v.cu_atoms, _streaks(v.atom_p, f, T['cu'][0] - 1.5, length=0.12) if cu_fx >= 0.003 else [])
    v.lights['depo'].data.energy = 10.0 * max(ti_fx, cu_fx)
