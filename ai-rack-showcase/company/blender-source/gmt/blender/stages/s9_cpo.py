"""Shots 'cpo' (176-192) and 'oe' (188-203), stage S9: the next step, co-packaged optics.

cpo (mm): switch substrate 100 x 100 x 2 (dark green-grey solder mask), pale grey interposer 40 x 40 with
the switch die 34 x 34 (dark mirror silicon); 16 optical engines, 4 per side (layout after OIF IA fig. 3,
proc-59): PIC + EIC + glass FAU block at the outer edge + a 4 mm ribbon running radially outward and
fading out. Deviation from the brief (documented in STATUS.md): pitch 15 mm and PIC 14 x 9 mm so the
corner engines of adjacent sides do not overlap (20 mm pitch with 16 mm PICs collides at the corners).
OE* = front side (-Y), second from the right; f184-192 a faint cyan edge glint on its FAU.

oe (mm under a root scaled 10, 1 BU = 0.1 mm; REVIEW2 item 1): OE*'s PIC as a polished dark die with a REAL
front-left corner (front edge 0.35 in front of the first coupler row, left edge 0.42 left of the first column,
0.02 bevel, 0.25 of dark side face); only its back and right side fade (open-front world-XY mask, p 6, narrow
band 0.94-1.0, HOLDOUT). 12 x 10 grating couplers at 0.127 pitch (proc-66). A compact 2D glass FAU block (grid
+ 0.12 margin = 1.64 x 1.38, 0.5 high, crisp edge lines, 120 fibres through it) fades in 188-190, descends
from +0.90 to +0.12 over 190-196 (camera target fixed at the grid), corrects an XY error 194-197, then the
couplers light row by row front to back (row k at 196 + 0.4 k): a saturated cyan spot on the coupler, a column
crossing the 0.12 gap (bright at the chip, fading upward) and a core line up the fibre. 示意 + 不按比例.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

CORE = (0.95, 0.99, 1.0)
HALO = (0.04, 0.58, 0.74)
PITCH_OE = 15.0
PIC = (14.0, 9.0, 0.8)
R0 = 30.0                     # inner edge of the engine band
OE_STAR = (7.5, -(R0 + PIC[1] / 2))   # front side, second from the right

GP = 0.127                    # coupler pitch (mm)
NX, NY = 12, 10
U = 10.0


def mat_si(name, base=(0.035, 0.04, 0.05), film=380.0, rough=0.12, metal=0.4):
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, base, metal=metal, rough=rough, spec=0.5)
    p.inputs['Thin Film Thickness'].default_value = film
    p.inputs['Thin Film IOR'].default_value = 1.45
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def engine_frames():
    """[(centre (x, y), angle)] of the 16 engines; angle rotates local +Y (outward) to the side normal."""
    out = []
    for side in range(4):
        ang = side * math.pi / 2          # side 0 = -Y (front), 1 = +X, 2 = +Y, 3 = -X
        for k in range(4):
            t = (k - 1.5) * PITCH_OE
            loc = Vector((t, -(R0 + PIC[1] / 2), 0.0))
            R = Matrix.Rotation(ang, 3, 'Z')
            out.append((R @ loc, ang, side, k))
    return out


class CpoShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        sub = C.mat_pbr('CPO substrate', (0.025, 0.06, 0.045), rough=0.45, coat=0.2, bump=0.04, bump_dist=0.01, noise_scale=3.0)
        inter = C.mat_pbr('CPO interposer', (0.48, 0.49, 0.50), rough=0.4)
        die = mat_si('CPO switch die', rough=0.08)
        pic = mat_si('CPO PIC', base=(0.05, 0.055, 0.065), film=300.0, rough=0.16)
        eic = mat_si('CPO EIC', base=(0.02, 0.02, 0.035), film=520.0, rough=0.12)
        glass = C.mat_clear('CPO FAU glass', alpha=0.05, gloss=0.5, rough=0.06, edge=0.25)
        rib = C.mat_fade_u(C.mat_pbr('CPO ribbon', (0.30, 0.38, 0.44), rough=0.4), 0.5, 1.0, invert=True)
        cap = C.mat_pbr('CPO decap', (0.55, 0.52, 0.45), rough=0.4)
        self.m_glint = C.mat_line('CPO glint', (0.05, 0.62, 0.80), 11.0)
        C.box_minmax('cpo_sub', (-50, -50, -2.0), (50, 50, 0.0), sub, coll, bevel=0.4)
        C.box_minmax('cpo_inter', (-20, -20, 0.0), (20, 20, 1.0), inter, coll, bevel=0.15)
        C.box_minmax('cpo_die', (-17, -17, 1.0), (17, 17, 1.8), die, coll, bevel=0.1)
        for k in range(12):
            t = -16 + 32 * k / 11.0
            for (x, y) in ((t, -19.0), (t, 19.0), (-19.0, t), (19.0, t)):
                C.box_minmax('decap_%d_%.0f_%.0f' % (k, x, y), (x - 0.5, y - 0.3, 1.0), (x + 0.5, y + 0.3, 1.45), cap, coll, bevel=0.05)
        self.star = None
        for (c, ang, side, k) in engine_frames():
            e = C.new_empty('oe_%d_%d' % (side, k), coll)
            e.location = c
            e.rotation_euler = (0, 0, ang)
            hx, hy, hz = PIC[0] / 2, PIC[1] / 2, PIC[2]
            C.box_minmax('pic_%d_%d' % (side, k), (-hx, -hy, 0.0), (hx, hy, hz), pic, coll, bevel=0.06, parent=e)
            C.box_minmax('eic_%d_%d' % (side, k), (-3.5 - 2.0, -2.5 + 0.5, hz), (3.5 - 2.0, 2.5 + 0.5, hz + 0.5), eic, coll, bevel=0.05, parent=e)
            fau = C.box_minmax('fau_%d_%d' % (side, k), (-4.0 + 2.5, -hy - 3.0 + 0.4, hz), (4.0 + 2.5, -hy + 0.4, hz + 1.5), glass, coll, bevel=0.08, parent=e)
            pts = [Vector((2.5, -hy - 2.4, hz + 0.75)), Vector((2.5, -hy - 8, hz + 0.9)), Vector((2.5 + 0.5, -hy - 18, hz + 0.3)),
                   Vector((2.5 + 1.0, -hy - 31, hz - 1.2))]
            rb = C.ribbon_bm(C.catmull(pts, 10), 4.0, normal=(0, 0, 1))
            ob = C._bm_object('ribbon_%d_%d' % (side, k), rb, rib, coll)
            sol = ob.modifiers.new('thick', 'SOLIDIFY')
            sol.thickness = 0.35
            ob.parent = e
            if side == 0 and k == 2:
                self.star = e
                # a 0.6 mm cyan edge line along the FAU's outer top edge (0.15 mm was below a pixel)
                gl = C.box_minmax('star_glint', (-4.0 + 2.5, -hy - 3.0 + 0.40, hz + 1.50), (4.0 + 2.5, -hy - 2.2 + 0.40, hz + 1.58),
                                  self.m_glint, coll, parent=e)
                C.emitter_only(gl)
        self.cam = C.new_camera('Cam_cpo', coll, 50)
        self.cam.data.clip_start = 1.0
        sc = bpy.context.scene
        pts = [Vector((x, y, z)) for x in (-64, 64) for y in (-64, 64) for z in (-2, 2)]
        t0, d0 = C.fit_view(sc, self.cam, pts, (0, 0, 0), -22, 52, 50, 0.14)
        t1, d1 = C.fit_view(sc, self.cam, pts, (0, 0, 0), -22, 55, 50, 0.10)
        star = Vector((OE_STAR[0], OE_STAR[1], 1.0))
        t1 = Vector(t1).lerp(star, 0.25)
        self.K = [(176, (t0, -22.0, 52.0, d0, 50.0)), (192, (tuple(t1), -22.0, 55.0, d1, 50.0))]
        C.studio_rig(coll, (0, 0, 0), 55.0, k=0.40, prefix='CPO_', rot_z=-22.0, rim_k=0.6)

    def apply(self, f):
        C.set_ctrl(self.m_glint, 'CTRL_level', C.ramp(f, 184, 187) * (0.85 + 0.15 * math.sin(f * 0.9)))
        C.cam_keys_apply(self.cam, f, self.K)


# ------------------------------------------------------------------ oe close-up
# REVIEW2 item 1: a polished dark die with a real front edge (0.35 in front of the first coupler row, 0.02
# bevel, dark side face 0.30 deep), an open-front patch mask (only the back and the sides fade, narrow band),
# a compact 2D FAU block (grid + 0.12 margin, 0.5 high), light crossing the 0.12 gap, a visible descent.
OE_HX, OE_HY = (NX - 1) * GP / 2, (NY - 1) * GP / 2          # grid half extents (0.6985, 0.5715)
OE_FRONT = -OE_HY - 0.35                                      # die front edge y (mm)
OE_BLOCK = (2 * OE_HX + 0.24, 2 * OE_HY + 0.24, 0.16)         # REVIEW3 item 2: a THIN glass plate (grid + 0.12 margin)
OE_FIB_R = 0.042                                              # fibre radius: a dense bundle at the 0.127 pitch
OE_FIB_TOP = 1.15                                             # fibres rise to this height above the plate bottom
OE_FIB_FADE = (0.30, 1.10)                                    # ... fully opaque to 0.30, gone at 1.10
OE_H0, OE_H1 = 0.75, 0.12                                     # plate bottom: start of the descent -> coupling gap
OE_ERR = (0.09, 0.06)                                         # XY error before the correction (194-197)
OE_LEFT = -OE_HX - 0.42                                       # die left edge x (crisp front-left corner)
OE_MASK = dict(cx=0.10, yc=0.0, ax=1.30, ay=OE_HY + 0.45, p=6.0, inner=0.94)   # (pass 3 mask, kept for reference)
OE_DIE_FADE = {'X1': (1.42, 0.14), 'Y1': (1.06, 0.22)}       # alpha-0 position and fade width (mm): right, back
                                                              # (REVIEW4 item 8: right 0.24 -> 0.14, no dark smear)
OE_TGT = (0.08, 0.0, 0.26)                                    # camera target (mm): fixed at the grid


def mat_pic_top(name, ng):
    """PIC top surface: polished dark silicon with the 12 x 10 grating-coupler grid (6 fine lines per coupler,
    slightly brighter etched silicon with a faint gold cast), object space in mm."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, OE_SI, metal=0.3, rough=0.10, spec=0.5)
    p.inputs['Thin Film Thickness'].default_value = 0.0
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    pitch = GP

    def cellmask(s, half, n, size):
        v = C.mnode(N, L, 'ADD', s, half)
        idx = C.mnode(N, L, 'ROUND', C.mnode(N, L, 'DIVIDE', v, pitch))
        inside = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'GREATER_THAN', idx, -0.5), C.mnode(N, L, 'LESS_THAN', idx, n - 0.5))
        d = C.mnode(N, L, 'ABSOLUTE', C.mnode(N, L, 'SUBTRACT', v, C.mnode(N, L, 'MULTIPLY', idx, pitch)))
        return C.mnode(N, L, 'MULTIPLY', inside, C.mnode(N, L, 'LESS_THAN', d, size / 2)), C.mnode(N, L, 'SUBTRACT', v, C.mnode(N, L, 'MULTIPLY', idx, pitch))
    mx, dx = cellmask(sep.outputs['X'], OE_HX, NX, 0.05)
    my, _ = cellmask(sep.outputs['Y'], OE_HY, NY, 0.04)
    patch = C.mnode(N, L, 'MULTIPLY', mx, my)
    top = C.mnode(N, L, 'GREATER_THAN', sep.outputs['Z'], -0.004)
    patch = C.mnode(N, L, 'MULTIPLY', patch, top)
    lines = C.mnode(N, L, 'GREATER_THAN', C.mnode(N, L, 'SINE', C.mnode(N, L, 'MULTIPLY', dx, 2 * math.pi * 6 / 0.05)), 0.0)
    g = C.mnode(N, L, 'MULTIPLY', patch, C.mnode(N, L, 'ADD', 0.45, C.mnode(N, L, 'MULTIPLY', lines, 0.55)))
    cm = N.new('ShaderNodeMix'); cm.data_type = 'RGBA'
    L.new(g, cm.inputs['Factor'])
    cm.inputs['A'].default_value = (*OE_SI, 1)
    cm.inputs['B'].default_value = (0.46, 0.39, 0.25, 1)
    L.new(cm.outputs['Result'], p.inputs['Base Color'])
    L.new(C.mnode(N, L, 'ADD', 0.10, C.mnode(N, L, 'MULTIPLY', g, 0.22)), p.inputs['Roughness'])
    L.new(C.mnode(N, L, 'ADD', 0.3, C.mnode(N, L, 'MULTIPLY', g, 0.5)), p.inputs['Metallic'])
    L.new(p.outputs[0], out.inputs['Surface'])
    C.apply_mask(m, ng, holdout=True)
    return m


OE_SI = (0.030, 0.032, 0.036)          # neutral dark silicon (no thin-film hue: REVIEW2 item 1, no lilac)


def mat_column(name, strength, alpha):
    """Saturated cyan light column (reads on both pages): cyan-white along the axis facing the camera, #38c9df
    toward the silhouette, alpha falling toward the silhouette; CTRL_level scales strength and alpha."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 1.0)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*HALO, 1)
    mixc.inputs['B'].default_value = (0.55, 0.95, 1.0, 1)
    L.new(C.mnode(N, L, 'POWER', face, 3.0), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', face, 0.8), strength), lvl), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', face, 0.5), lvl), alpha, clamp_=True), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def fade_band(mat, z_top, inside, a, b):
    """Fibre alpha along object Z: `inside` (faint) below the block top z_top, 1 just above it, 1 -> 0 from a to b."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    up = N.new('ShaderNodeMapRange'); up.interpolation_type = 'SMOOTHSTEP'
    up.inputs['From Min'].default_value = z_top - 0.03
    up.inputs['From Max'].default_value = z_top + 0.04
    up.inputs['To Min'].default_value = inside
    L.new(sep.outputs['Z'], up.inputs['Value'])
    dn = N.new('ShaderNodeMapRange'); dn.interpolation_type = 'SMOOTHSTEP'
    dn.inputs['From Min'].default_value = b
    dn.inputs['From Max'].default_value = a
    L.new(sep.outputs['Z'], dn.inputs['Value'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'MULTIPLY', up.outputs['Result'], dn.outputs['Result']), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def mat_fibre_rod(name, centre=(0.66, 0.84, 0.91), rim=(0.16, 0.25, 0.31), a_centre=0.16, a_rim=0.80, emit=1.0):
    """REVIEW3 item 2: one fibre of the 2D bundle, self-lit (deterministic, the same on both pages): a light pale-cyan
    centre and a mid blue-grey silhouette, more opaque toward the silhouette, so 120 dense rods read as a bundle of
    fibres on #f3f5f9 (the edges) and on #080b13 (the centres)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])             # 1 at the axis, 0 at the silhouette
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*rim, 1)
    mixc.inputs['B'].default_value = (*centre, 1)
    L.new(C.mnode(N, L, 'POWER', face, 1.2), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    em.inputs['Strength'].default_value = emit
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'ADD', a_rim, C.mnode(N, L, 'MULTIPLY', face, a_centre - a_rim), clamp_=True), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def chip_bm(x0, x1, y0, y1, z0, z1):
    """Die block; the +Z face gets material index 1 (the coupler surface), the rest index 0 (side)."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((x0 + (v.co.x + 0.5) * (x1 - x0), y0 + (v.co.y + 0.5) * (y1 - y0), z0 + (v.co.z + 0.5) * (z1 - z0)))
    for fc in bm.faces:
        fc.material_index = 1 if fc.normal.z > 0.5 else 0
    return bm


class OeShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        root = C.new_empty('OE_root', coll)
        root.scale = (U, U, U)
        self.root = root
        # REVIEW3 items 1 + 2: the die's back and right side fade LINEARLY along their own axes (box fade in the die
        # frame, mm); the rounded superellipse corner read as a grey blob behind the fibre bundle on the light page
        self.mask = C.box_fade_group('FADE_oe', root)
        C.set_mask(self.mask, X1=OE_DIE_FADE['X1'][0], X1W=OE_DIE_FADE['X1'][1], Y1=OE_DIE_FADE['Y1'][0],
                   Y1W=OE_DIE_FADE['Y1'][1])
        top = mat_pic_top('OE PIC top', self.mask)
        side = C.apply_mask(C.mat_pbr('OE PIC side', (0.018, 0.019, 0.022), metal=0.3, rough=0.32), self.mask, holdout=True)
        # the die: front edge 0.35 in front of the first coupler row and left edge 0.42 left of the first column
        # (a real bevelled corner toward the camera), 0.25 of dark side face below them; back and right fade
        die = C._bm_object('oe_die', chip_bm(OE_LEFT, 1.9, OE_FRONT, 1.8, -0.25, 0.0), side, coll)
        die.data.materials.append(top)
        bv = die.modifiers.new('bevel', 'BEVEL')
        bv.width = 0.02
        bv.segments = 3
        bv.limit_method = 'ANGLE'
        for p_ in die.data.polygons:
            p_.use_smooth = True
        die.data.set_sharp_from_angle(angle=math.radians(40))
        C.parent_keep(die, root)
        # the glass 2D FAU block (grid + 0.12 margin, 0.5 high) with 120 fibres running through it to its bottom
        # face and rising out of its top; core dots on the bottom face, light columns per row
        self.m_glass = C.mat_alpha(C.mat_ill_glass('OE FAU glass', body=(0.62, 0.84, 0.90), base_alpha=0.035, rim_alpha=0.62,
                                                   base_emit=0.05, rim_emit=0.95))
        # REVIEW3 item 2: a dense bundle of self-lit fibre rods held by the thin plate, rising and fading along their
        # length (inside the plate they show through the glass at 0.75)
        self.m_fib = C.mat_alpha(fade_band(mat_fibre_rod('OE fibre'), OE_BLOCK[2], 0.75, OE_FIB_FADE[0], OE_FIB_FADE[1]))
        self.m_edge = C.mat_alpha(C.mat_line('OE block edge', (0.55, 0.88, 0.95), 1.6, alpha=0.75))
        glass, fib = self.m_glass, self.m_fib
        self.fau = C.parent_keep(C.new_empty('oe_fau', coll), root)
        bx_, by_, bz_ = OE_BLOCK
        C.box_minmax('oe_fau_block', (-bx_ / 2, -by_ / 2, 0.0), (bx_ / 2, by_ / 2, bz_), glass, coll, bevel=0.012, parent=self.fau)
        # crisp bottom edges (the face that hovers over the chip) + the four vertical edges
        bm = bmesh.new()
        ew = 0.008
        for (x0, y0, x1, y1) in ((-bx_ / 2, -by_ / 2, bx_ / 2, -by_ / 2 + ew), (-bx_ / 2, by_ / 2 - ew, bx_ / 2, by_ / 2),
                                 (-bx_ / 2, -by_ / 2, -bx_ / 2 + ew, by_ / 2), (bx_ / 2 - ew, -by_ / 2, bx_ / 2, by_ / 2)):
            bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation(((x0 + x1) / 2, (y0 + y1) / 2, 0.004)) @
                                  Matrix.Diagonal((x1 - x0, y1 - y0, 0.008, 1.0)))
        for sx in (-1, 1):
            for sy in (-1, 1):
                bmesh.ops.create_cube(bm, size=1.0, matrix=Matrix.Translation((sx * (bx_ / 2 - ew / 2), sy * (by_ / 2 - ew / 2), bz_ / 2)) @
                                      Matrix.Diagonal((ew, ew, bz_, 1.0)))
        uvl = bm.loops.layers.uv.new('UVMap')
        for fc in bm.faces:
            for lp in fc.loops:
                lp[uvl].uv = (1.0, 0.0)
        eo = C._bm_object('oe_block_edges', bm, self.m_edge, coll)
        C.emitter_only(eo)
        C.parent_keep(eo, self.fau)
        bm = bmesh.new()
        for i in range(NX):
            for k in range(NY):
                bmesh.ops.create_cone(bm, cap_ends=False, segments=14, radius1=OE_FIB_R, radius2=OE_FIB_R, depth=OE_FIB_TOP,
                                      matrix=Matrix.Translation((-OE_HX + GP * i, -OE_HY + GP * k, OE_FIB_TOP / 2)))
        ob = C._bm_object('oe_fibres', bm, fib, coll)
        for p_ in ob.data.polygons:
            p_.use_smooth = True
        C.parent_keep(ob, self.fau)
        # per-row light (REVIEW2 item 1): a soft saturated cyan spot on each coupler, a short column crossing the
        # 0.12 gap from the coupler up to the block bottom (bright at the chip, fading upward) and a thin core
        # line continuing up the fibre inside the block (fading upward over 0.35). No pin heads.
        self.m_rows = []
        for k in range(NY):
            y = -OE_HY + GP * k
            ms = C.mat_glow_gauss('OE row spot %d' % k, core=(0.80, 0.98, 1.0), halo=HALO, strength=9.0, sigma=0.50, core_sigma=0.20)
            mg = C.mat_fade_axis(mat_column('OE row gap %d' % k, 5.0, 0.95), 'Z', a=-0.02, b=0.26, coord='Object')
            mc = C.mat_fade_axis(mat_column('OE row core %d' % k, 6.0, 0.95), 'Z', a=0.05, b=OE_CORE_LEN, coord='Object')
            for mm in (ms, mg, mc):
                C.set_ctrl(mm, 'CTRL_level', 0.0)
            self.m_rows.append((ms, mg, mc))
            bms, bmg, bmc = bmesh.new(), bmesh.new(), bmesh.new()
            for i in range(NX):
                x = -OE_HX + GP * i
                bmesh.ops.create_uvsphere(bms, u_segments=16, v_segments=8, radius=0.046, matrix=Matrix.Translation((x, y, 0.006)))
                bmesh.ops.create_cone(bmg, cap_ends=False, segments=12, radius1=0.011, radius2=0.011, depth=OE_H1,
                                      matrix=Matrix.Translation((x, y, OE_H1 / 2)))
                bmesh.ops.create_cone(bmc, cap_ends=False, segments=10, radius1=0.013, radius2=0.013, depth=OE_CORE_LEN,
                                      matrix=Matrix.Translation((x, y, OE_CORE_LEN / 2)))
            for nm, b_, mat_, par in (('oe_spot%d' % k, bms, ms, root), ('oe_gap%d' % k, bmg, mg, root),
                                      ('oe_core%d' % k, bmc, mc, self.fau)):
                d = C._bm_object(nm, b_, mat_, coll)
                for p in d.data.polygons:
                    p.use_smooth = True
                C.emitter_only(d, glossy=False)
                C.parent_keep(d, par)
        # the block and the fibres are not mirrored by the polished die (the die stays dark; the bright edge
        # lines are, which doubles the hover cue)
        for ob in coll.objects:
            if ob.name.startswith(('oe_fau_block', 'oe_fibres')):
                ob.visible_glossy = False
        self.cam = C.new_camera('Cam_oe', coll, 85)
        self.cam.data.clip_start = 1.0
        # REVIEW2 item 1: no lilac in the polished die (violet rim far off the mirror direction, rims low)
        C.studio_rig(coll, (0, 0, 0), 22.0, k=0.40, prefix='OE_', rot_z=OE_RIG_ROT, rim_k=OE_RIM, back_k=OE_BACK)

    def apply(self, f):
        a = C.ramp(f, 188, 190)
        h = C.lerp(OE_H0, OE_H1, C.ramp(f, 190, 196))
        err = 1.0 - C.ramp(f, 194, 197)
        self.fau.location = (OE_ERR[0] * err, OE_ERR[1] * err, h)
        for m in (self.m_glass, self.m_fib, self.m_edge):
            C.set_ctrl(m, 'CTRL_alpha', a)
        for k, (ms, mg, mc) in enumerate(self.m_rows):
            t0 = 196.0 + 0.4 * k
            lv = C.ramp(f, t0, t0 + 1.2)
            C.set_ctrl(ms, 'CTRL_level', lv)
            C.set_ctrl(mg, 'CTRL_level', lv)
            C.set_ctrl(mc, 'CTRL_level', 0.85 * lv)
        t = C.ramp(f, 188, 201)               # still from 201: the page fades over the 201-203 hold
        el = C.lerp(OE_EL[0], OE_EL[1], t)
        fw = math.exp(C.lerp(math.log(OE_FW[0]), math.log(OE_FW[1]), t))
        C.place_camera(self.cam, tuple(v * U for v in OE_TGT), -30.0, el, fw * U * 85.0 / 36.0, 85.0)


OE_CORE_LEN = 0.85           # lit core line up each fibre (fading along it)
OE_RIG_ROT = 60.0
OE_RIM = 0.25
OE_BACK = 0.0
OE_EL = (38.0, 42.0)
OE_FW = (4.9, 4.6)


def build(coll, variant='cpo', **kw):
    return CpoShot(coll) if variant == 'cpo' else OeShot(coll)
