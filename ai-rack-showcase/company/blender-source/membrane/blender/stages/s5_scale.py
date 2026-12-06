"""Shots 'scale2' and 'scale3' - stage 5 zoom levels after the fibre end face ('scale1' in s3_ring).

scale2: the lumen-side skin seen close: a smooth polymer surface with scattered round dark pores
        (look of the deck surface SEM), a soft-edged patch floating in the dark; the camera pushes
        toward one pore.
scale3: one pore at nanometre scale. Units: 1.0 = 100 nm. The main pore is 100 nm across, smaller
        ones 60 nm. Reference spheres: EV ~119 nm (violet, too large: they roll on across the
        surface with the flow) and AAV ~25 nm (cyan, small: they drop into the pores). A thin ring
        on the main pore's rim is the visual size cue (no characters; sizes are in the caption).
"""
import math

import bpy
import bmesh
from mathutils import Matrix, Vector

from lib import common as C


# scale3 slab outline: a soft-cornered superellipse in world XY (cx, cy, ax, ay), exponent SLAB_P, sized
# so that its projection stays inside the central ~84 % of the frame for the whole shot (camera 98-107).
# Alpha is 1 for d < SLAB_D0 and falls smoothly to 0 at d = 1. The fade is mixed with a HOLDOUT, not a
# transparent BSDF: the fading top surface hides the pore walls below it instead of showing them as
# ghosts (pass 1 read as a grey glow around the slab).
SLAB_ELLIPSE = (0.0, 0.55, 3.1, 2.75)
SLAB_P = 3.0
SLAB_D0 = 0.85


def ellipse_d(x, y, e=SLAB_ELLIPSE, p=SLAB_P):
    cx, cy, ax, ay = e
    return (abs((x - cx) / ax) ** p + abs((y - cy) / ay) ** p) ** (1.0 / p)


def ellipse_mask(nt, e=SLAB_ELLIPSE, d0=SLAB_D0, p=SLAB_P):
    """Shader socket: 1 inside the slab core, smooth fall to 0 at its outline (world XY)."""
    N, L = nt.nodes, nt.links
    cx, cy, ax, ay = e
    geo = N.new('ShaderNodeNewGeometry')
    sub = N.new('ShaderNodeVectorMath'); sub.operation = 'SUBTRACT'
    sub.inputs[1].default_value = (cx, cy, 0.0)
    L.new(geo.outputs['Position'], sub.inputs[0])
    sc = N.new('ShaderNodeVectorMath'); sc.operation = 'MULTIPLY'
    sc.inputs[1].default_value = (1.0 / ax, 1.0 / ay, 0.0)
    L.new(sub.outputs[0], sc.inputs[0])
    ab = N.new('ShaderNodeVectorMath'); ab.operation = 'ABSOLUTE'
    L.new(sc.outputs[0], ab.inputs[0])
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(ab.outputs[0], sep.inputs[0])
    terms = []
    for k in ('X', 'Y'):
        pw = N.new('ShaderNodeMath'); pw.operation = 'POWER'; pw.inputs[1].default_value = p
        L.new(sep.outputs[k], pw.inputs[0])
        terms.append(pw)
    ad = N.new('ShaderNodeMath'); ad.operation = 'ADD'
    L.new(terms[0].outputs[0], ad.inputs[0]); L.new(terms[1].outputs[0], ad.inputs[1])
    rt = N.new('ShaderNodeMath'); rt.operation = 'POWER'; rt.inputs[1].default_value = 1.0 / p
    L.new(ad.outputs[0], rt.inputs[0])
    fd = N.new('ShaderNodeMapRange'); fd.interpolation_type = 'SMOOTHERSTEP'
    fd.inputs['From Min'].default_value = 1.0; fd.inputs['From Max'].default_value = d0
    L.new(rt.outputs[0], fd.inputs['Value'])
    return fd.outputs[0]


def mat_skin(name, pore_scale, radial_fade, holes=True, base=0.56, ellipse=False):
    """Smooth PES skin; optional shader pores; soft radial alpha fade (r0, r1) in object XY, or
    (ellipse=True) the scale3 slab outline from ellipse_mask()."""
    mat = bpy.data.materials.new(name)
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Roughness'].default_value = 0.42
    p.inputs['Sheen Weight'].default_value = 0.35
    p.inputs['Specular IOR Level'].default_value = 0.45
    tc = N.new('ShaderNodeTexCoord')
    col_base = (base, base * 1.005, base * 1.012, 1)
    # gentle surface undulation like the SEM
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = pore_scale * 0.18
    nz.inputs['Detail'].default_value = 3.0
    L.new(tc.outputs['Object'], nz.inputs['Vector'])
    height = nz.outputs['Fac']
    if holes:
        vo = N.new('ShaderNodeTexVoronoi')
        vo.inputs['Scale'].default_value = pore_scale
        vo.inputs['Randomness'].default_value = 0.85
        L.new(tc.outputs['Object'], vo.inputs['Vector'])
        sepc = N.new('ShaderNodeSeparateColor')
        L.new(vo.outputs['Color'], sepc.inputs[0])
        rr = N.new('ShaderNodeMapRange')
        rr.inputs['To Min'].default_value = 0.09
        rr.inputs['To Max'].default_value = 0.24
        L.new(sepc.outputs[0], rr.inputs['Value'])
        # only about 60 % of cells carry a pore
        keep = N.new('ShaderNodeMath'); keep.operation = 'GREATER_THAN'; keep.inputs[1].default_value = 0.25
        L.new(sepc.outputs[1], keep.inputs[0])
        d = N.new('ShaderNodeMath'); d.operation = 'SUBTRACT'
        L.new(vo.outputs['Distance'], d.inputs[0]); L.new(rr.outputs[0], d.inputs[1])
        hole = N.new('ShaderNodeMapRange'); hole.interpolation_type = 'SMOOTHSTEP'
        hole.inputs['From Min'].default_value = 0.025; hole.inputs['From Max'].default_value = -0.015
        L.new(d.outputs[0], hole.inputs['Value'])
        hk = N.new('ShaderNodeMath'); hk.operation = 'MULTIPLY'
        L.new(hole.outputs[0], hk.inputs[0]); L.new(keep.outputs[0], hk.inputs[1])
        cm = N.new('ShaderNodeMix'); cm.data_type = 'RGBA'
        L.new(hk.outputs[0], cm.inputs['Factor'])
        cm.inputs['A'].default_value = col_base
        cm.inputs['B'].default_value = (0.02, 0.021, 0.025, 1)
        L.new(cm.outputs['Result'], p.inputs['Base Color'])
        hsum = N.new('ShaderNodeMath'); hsum.operation = 'SUBTRACT'
        L.new(height, hsum.inputs[0]); L.new(hk.outputs[0], hsum.inputs[1])
        height = hsum.outputs[0]
    else:
        p.inputs['Base Color'].default_value = col_base
    bp = N.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = 0.6
    bp.inputs['Distance'].default_value = 0.6 / pore_scale
    L.new(height, bp.inputs['Height'])
    L.new(bp.outputs[0], p.inputs['Normal'])
    # alpha fade toward the edges
    if ellipse:
        fade = ellipse_mask(nt)
    else:
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        cx = N.new('ShaderNodeCombineXYZ')
        L.new(sep.outputs['X'], cx.inputs['X']); L.new(sep.outputs['Y'], cx.inputs['Y'])
        ln = N.new('ShaderNodeVectorMath'); ln.operation = 'LENGTH'
        L.new(cx.outputs[0], ln.inputs[0])
        fd = N.new('ShaderNodeMapRange'); fd.interpolation_type = 'SMOOTHSTEP'
        fd.inputs['From Min'].default_value = radial_fade[1]; fd.inputs['From Max'].default_value = radial_fade[0]
        L.new(ln.outputs['Value'], fd.inputs['Value'])
        fade = fd.outputs[0]
    tr = N.new('ShaderNodeHoldout' if ellipse else 'ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(fade, mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(p.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def grid_patch(name, coll, size, n, mat, bend=0.0):
    """Subdivided square patch in XY (normal +Z), optionally bent like the inside of a tube."""
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=n, y_segments=n, size=size / 2)
    if bend:
        for v in bm.verts:
            v.co.z += bend * (v.co.y ** 2)
    return C.mesh_object(name, bm, coll, mat, smooth=True)


def pore_slab(name, coll, mat, pores, size=7.0, depth=1.6, n=140):
    """Thin polymer slab (top at z=0) with cylindrical pores [(x, y, r)] bored through it."""
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=n, y_segments=n, size=size / 2)
    top = list(bm.faces)
    bmesh.ops.solidify(bm, geom=top, thickness=depth)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    me.materials.append(mat)
    cb = bmesh.new()
    for (x, y, r) in pores:
        bmesh.ops.create_cone(cb, cap_ends=True, segments=48, radius1=r, radius2=r, depth=depth * 3,
                              matrix=Matrix.Translation((x, y, 0)))
    cme = bpy.data.meshes.new(name + '_cut')
    cb.to_mesh(cme)
    cb.free()
    cut = bpy.data.objects.new(name + '_cut', cme)
    coll.objects.link(cut)
    mod = ob.modifiers.new('pores', 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.solver = 'EXACT'
    mod.object = cut
    dg = bpy.context.evaluated_depsgraph_get()
    new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
    ob.modifiers.remove(mod)
    ob.data = new
    bpy.data.objects.remove(cut)
    bpy.data.meshes.remove(cme)
    # keep only the top surface and the pore walls: the underside and the outer rim faces would show
    # through the fading edge as a grey haze
    bm = bmesh.new()
    bm.from_mesh(new)
    h = size / 2 - 1e-3
    drop = [fc for fc in bm.faces
            if fc.calc_center_median().z < -depth + 1e-3 or
            max(abs(fc.calc_center_median().x), abs(fc.calc_center_median().y)) > h]
    bmesh.ops.delete(bm, geom=drop, context='FACES')
    bm.to_mesh(new)
    bm.free()
    # rounded pore lips: bevel the hole rims
    bv = ob.modifiers.new('lip', 'BEVEL')
    bv.width = 0.06
    bv.segments = 3
    bv.limit_method = 'ANGLE'
    bv.angle_limit = math.radians(50)
    for p in new.polygons:
        p.use_smooth = True
    return ob


class ScaleShot(C.Shot):

    def __init__(self, coll, level):
        super().__init__(coll)
        self.level = level
        self.cam = C.new_camera('S_Cam%d' % level, coll, 50)
        if level == 2:
            # final pass: a bounded patch that stays inside the frame for the whole shot (pass 2 faded at r 2.0-3.4
            # and pushed to dist 2.6, so the skin covered the frame edge to edge = a bright flash on the page)
            m = mat_skin('Skin surface', pore_scale=8.0, radial_fade=(0.75, 1.45), base=0.5)
            self.patch = grid_patch('S_skin', coll, 7.2, 96, m, bend=-0.03)
            C.studio_rig(coll, (0, 0, 0), 0.8, k=0.18, prefix='S2_')
            self.K = [
                (93, ((0.0, 0.0, 0.0), 0.0, 40.0, 7.0, 50.0)),
                (101, ((0.05, 0.0, 0.0), 0.0, 50.0, 4.6, 50.0)),
            ]
        else:
            m = mat_skin('Pore slab', pore_scale=0.9, radial_fade=(1.6, 3.4), holes=False, base=0.42, ellipse=True)
            self.pores = [(0.0, 0.0, 0.5), (1.55, 0.9, 0.3), (-1.35, 1.2, 0.3), (-0.6, -1.45, 0.42), (1.3, -1.25, 0.3),
                          (2.35, -0.25, 0.3), (-2.3, -0.3, 0.42)]
            self.slab = pore_slab('S_slab', coll, m, self.pores)
            # pore interiors go dark: a black disc deep inside each pore
            self.m_dark = C.mat_solid('Pore depth', (0.01, 0.01, 0.012), rough=0.9, spec=0.1)
            self._fade_like_slab(self.m_dark)
            for i, (x, y, r) in enumerate(self.pores):
                d = C.lathe('S_poredark%d' % i, [(0.0, 0.0), (r * 0.99, 0.0)], coll, self.m_dark, seg=40)
                d.location = (x, y, -0.55)
            # size cue: a thin ring on the main pore's rim
            self.m_ring = C.add_fade(C.mat_emit('Pore scale ring', C.ACCENT_CYAN, 2.2), 0.0)
            ring = C.tube_mesh('S_ring', 0.62, 0.595, 0.02, coll, self.m_ring, seg=96, axis='Z')
            ring.location = (0, 0, 0.03)
            self.m_ev = C.mat_particle('EV', C.C_FEED, strength=0.35)
            self.m_aav = C.mat_particle('AAV', C.C_PERMEATE, strength=0.9)
            sph = C.proto_sphere('S_sph', coll)
            self.pc_ev = C.point_cloud('S_ev', coll, sph, self.m_ev)
            self.pc_aav = C.point_cloud('S_aav', coll, sph, self.m_aav)
            # pass 2: rig scaled up (same k: powers follow s^2, same irradiance at the centre) so the 7-unit slab is lit
            # evenly; pass 1 (s 0.9) let the far edge fall ~45 % darker, a dark band on the light page
            C.studio_rig(coll, (0, 0, 0), 2.5, k=0.15, prefix='S3_')
            self.K = [
                (98, ((0.0, 0.3, 0.2), 0.0, 62.0, 12.5, 50.0)),
                (103, ((0.0, 0.2, 0.3), 0.0, 52.0, 10.6, 50.0)),
                (107, ((0.0, 0.2, 0.3), 0.0, 50.0, 10.3, 50.0)),
            ]

    @staticmethod
    def _fade_like_slab(mat):
        nt = mat.node_tree
        N, L = nt.nodes, nt.links
        out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
        src = out.inputs['Surface'].links[0].from_socket
        tr = N.new('ShaderNodeHoldout')
        mx = N.new('ShaderNodeMixShader')
        L.new(ellipse_mask(nt), mx.inputs['Fac'])
        L.new(tr.outputs[0], mx.inputs[1])
        L.new(src, mx.inputs[2])
        L.new(mx.outputs[0], out.inputs['Surface'])

    def particles(self, f):
        ev, rev = [], []
        R_EV = 0.595
        # EVs drift across the surface with the tangential flow (+X); never enter a pore
        for i, (y0, ph0) in enumerate(((0.05, 0.42), (1.15, 0.05), (-1.2, 0.71), (0.75, 0.88), (-0.55, 0.23))):
            x = -3.0 + ((ph0 + f * 0.017) % 1.0) * 6.0
            y = y0 + 0.08 * math.sin(f * 0.13 + i)
            # a pore under an EV lifts nothing: the EV is wider than the pore and rolls over it
            z = R_EV + 0.02
            env = C.smoothstep((0.97 - ellipse_d(x, y)) / 0.22)
            ev.append((x, y, z))
            rev.append(R_EV * env)
        aav, raa = [], []
        # AAVs fall into the pores and vanish into the depth
        for i in range(24):
            px, py, pr = self.pores[i % len(self.pores)]
            ph = (C.hash01(i, 7) + f * 0.045) % 1.0
            a = 2 * math.pi * C.hash01(i, 8)
            start = Vector((px + 1.1 * math.cos(a) - 0.5, py + 1.1 * math.sin(a), 0.9 + 0.5 * C.hash01(i, 9)))
            mouth = Vector((px + 0.15 * (C.hash01(i, 10) - 0.5), py + 0.15 * (C.hash01(i, 11) - 0.5), 0.12))
            deep = Vector((mouth.x, mouth.y, -0.8))
            if ph < 0.65:
                p = start.lerp(mouth, C.smoothstep(ph / 0.65))
            else:
                p = mouth.lerp(deep, (ph - 0.65) / 0.35)
            env = C.smoothstep(ph / 0.15) * C.smoothstep((1 - ph) / 0.2)
            aav.append(tuple(p))
            raa.append(0.125 * env)
        C.set_points(self.pc_ev, ev, rev)
        C.set_points(self.pc_aav, aav, raa)

    def apply(self, f):
        if self.level == 3:
            self.particles(f)
            C.set_ctrl(self.m_ring, 'CTRL_alpha', C.ramp(f, 100, 104))
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, level=2, **kw):
    return ScaleShot(coll, level)
