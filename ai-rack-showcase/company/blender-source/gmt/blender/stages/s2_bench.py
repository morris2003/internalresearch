"""The coupling bench (DIRECTOR.md S2 'Bench model') and the shots 'stack', 'pair', 'load'.

Everything is modelled in millimetres under a root empty whose scale converts to scene units
(stack / pair / load: 1 BU = 1 cm -> root scale 0.1; the 'ext' interior: 1 BU = 1 m -> 0.001).
Optical axis = +X. Module carrier on the LEFT (chip facet at x = CHIP_X), 6-axis stack on the
RIGHT, the FAU end face pointing -X at the chip edge.

Stack = parent chain of empties, each axis carries everything above it:
    root -> X_e (x) -> Y_e (y) -> Z_e (z) -> TX_e (theta-x, manual, static)
         -> TY_e (theta-y about the FAU end face) -> TZ_e (theta-z about the FAU end face) -> arm, gripper, FAU
theta-y / theta-z are eucentric (rotation centre at the FAU end face P0), like tile F.
Motion cue: a 1.5 mm cyan emission strip on one guide edge of every motorised axis; its level is the
axis speed (with a short afterglow), so an axis 'lights its rail' only while it moves. No arrows.
Illustration: stack geometry generic (示意); module parts enlarged ~2.5x (不按比例).
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

CHIP_X = -40.0            # chip facet (board +X edge) x, mm
AXIS_Z = 108.8            # waveguide / fibre axis height above the base plate top, mm
GAP_REST = 3.0            # FAU end face gap at the stack rest pose, mm
P0 = Vector((CHIP_X + GAP_REST, 0.0, AXIS_Z))   # FAU end-face centre at rest = theta pivot
STACK_X = 60.0            # x of the angular stages
FAU_L, FAU_W, FAU_H = 12.0, 8.0, 4.0
CYAN_LINE = (0.05, 0.60, 0.72)


# ------------------------------------------------------------------ materials
def materials():
    M = {}
    M['black'] = C.mat_pbr('Black anodised', (0.03, 0.032, 0.036), metal=0.5, rough=0.38, rough_var=0.05,
                           noise_scale=0.6, spec=0.5)
    M['black_satin'] = C.mat_pbr('Motor black satin', (0.022, 0.023, 0.026), metal=0.2, rough=0.5, rough_var=0.04,
                                 noise_scale=0.5)
    M['steel'] = C.mat_pbr('Satin steel', (0.62, 0.64, 0.66), metal=1.0, rough=0.26, rough_var=0.05,
                           stretch=(1.0, 40.0, 40.0), noise_scale=0.3, bump=0.01)
    M['chrome'] = C.mat_pbr('Chrome', (0.80, 0.81, 0.82), metal=1.0, rough=0.08)
    M['pcb'] = C.mat_pbr('Green PCB', (0.006, 0.048, 0.018), rough=0.42, coat=0.10, coat_rough=0.25)
    M['gold'] = C.mat_pbr('Gold', (0.95, 0.70, 0.36), metal=1.0, rough=0.25)
    M['silicon'] = mat_silicon('Silicon')
    M['glass'] = C.mat_glass('FAU glass', tint=(0.92, 0.98, 1.0), rough=0.02, ior=1.47, shadow=0.9, coat=0.0)
    M['glass_frost'] = C.mat_glass('FAU substrate glass', tint=(0.86, 0.94, 0.98), rough=0.22, ior=1.47, shadow=0.85)
    M['fibre'] = C.mat_pbr('Fibre cladding', (0.80, 0.86, 0.90), rough=0.25, coat=0.6)
    M['ribbon'] = C.mat_fade_u(C.mat_pbr('Fibre ribbon', (0.45, 0.55, 0.62), rough=0.4), 0.55, 1.0, invert=True)
    M['comp'] = C.mat_pbr('Component dark', (0.035, 0.036, 0.04), rough=0.4, coat=0.3)
    M['ceramic'] = C.mat_pbr('Ceramic', (0.62, 0.62, 0.60), rough=0.5)
    M['base'] = mat_base_plate('Base plate')
    M['knurl'] = mat_knurl('Knurled knob')
    M['ring_light'] = C.mat_emit('Ring light', (0.93, 0.96, 1.0), 9.0)
    return M


def mat_silicon(name):
    """Dark blue-grey polished silicon with a faint thin-film hue (violet -> teal) at grazing angles."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.035, 0.04, 0.05), metal=0.4, rough=0.12, spec=0.6)
    p.inputs['Thin Film Thickness'].default_value = 420.0
    p.inputs['Thin Film IOR'].default_value = 1.45
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_base_plate(name, pitch=25.0, hole=2.2):
    """Black anodised plate with a shallow tapped-hole grid (shader dots, object space, mm)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.03, 0.032, 0.036), metal=0.5, rough=0.4, spec=0.5)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])

    def cell(s):
        v = C.mnode(N, L, 'DIVIDE', s, pitch)
        fr = C.mnode(N, L, 'SUBTRACT', C.mnode(N, L, 'FRACT', C.mnode(N, L, 'ADD', v, 0.5)), 0.5)
        return C.mnode(N, L, 'MULTIPLY', fr, pitch)
    dx, dy = cell(sep.outputs['X']), cell(sep.outputs['Y'])
    d = C.mnode(N, L, 'SQRT', C.mnode(N, L, 'ADD', C.mnode(N, L, 'MULTIPLY', dx, dx), C.mnode(N, L, 'MULTIPLY', dy, dy)))
    mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = hole
    mr.inputs['From Max'].default_value = hole * 0.8
    L.new(d, mr.inputs['Value'])
    top = C.mnode(N, L, 'GREATER_THAN', sep.outputs['Z'], -0.5)
    hk = C.mnode(N, L, 'MULTIPLY', mr.outputs['Result'], top)
    cm = N.new('ShaderNodeMix'); cm.data_type = 'RGBA'
    L.new(hk, cm.inputs['Factor'])
    cm.inputs['A'].default_value = (0.03, 0.032, 0.036, 1)
    cm.inputs['B'].default_value = (0.004, 0.004, 0.005, 1)
    L.new(cm.outputs['Result'], p.inputs['Base Color'])
    rr = C.mnode(N, L, 'ADD', 0.38, C.mnode(N, L, 'MULTIPLY', hk, 0.4))
    L.new(rr, p.inputs['Roughness'])
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_ring_glow(name, r0, sigma, color=(0.45, 0.86, 0.95), strength=2.4, alpha=0.62):
    """Flat disc shader: a soft gaussian band of light around radius r0 (object space, mm), alpha
    exp(-((r - r0) / sigma)^2) x CTRL_level, cool cyan-white: the ring light's glow (reads on both pages)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 1.0)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    r = C.mnode(N, L, 'SQRT', C.mnode(N, L, 'ADD', C.mnode(N, L, 'MULTIPLY', sep.outputs['X'], sep.outputs['X']),
                                     C.mnode(N, L, 'MULTIPLY', sep.outputs['Y'], sep.outputs['Y'])))
    u = C.mnode(N, L, 'DIVIDE', C.mnode(N, L, 'SUBTRACT', r, r0), sigma)
    g = C.mnode(N, L, 'EXPONENT', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', u, u), -1.0))
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', g, lvl), strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', g, lvl), alpha, clamp_=True), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def mat_knurl(name):
    """Stainless with fine knurl ridges (bump on object-space angle around Y)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.66, 0.67, 0.69), metal=1.0, rough=0.3)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    ang = C.mnode(N, L, 'ARCTAN2', sep.outputs['Z'], sep.outputs['X'])
    wave = C.mnode(N, L, 'SINE', C.mnode(N, L, 'MULTIPLY', ang, 30.0))
    bp = N.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = 0.5
    bp.inputs['Distance'].default_value = 0.1
    L.new(wave, bp.inputs['Height'])
    L.new(bp.outputs['Normal'], p.inputs['Normal'])
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


# ------------------------------------------------------------------ geometry helpers (mm, parented)
def bx(name, lo, hi, mat, coll, parent, bevel=0.8):
    return C.box_minmax(name, lo, hi, mat, coll, bevel=bevel, segs=2, parent=parent)


def stepper(name, coll, parent, M, center, axis='X', length=40.0, size=42.0, direction=1):
    """Stepper motor: black satin body + satin-steel end caps + shaft stub, along an axis."""
    cx, cy, cz = center
    h = length / 2
    out = []
    ax = {'X': 0, 'Y': 1, 'Z': 2}[axis]

    def seg(a, b):
        lo = [cx - size / 2, cy - size / 2, cz - size / 2]
        hi = [cx + size / 2, cy + size / 2, cz + size / 2]
        lo[ax] = (center[ax] + a)
        hi[ax] = (center[ax] + b)
        return lo, hi
    lo, hi = seg(-h + 4, h - 4)
    out.append(bx(name + '_body', lo, hi, M['black_satin'], coll, parent, bevel=1.5))
    for k, (a, b) in enumerate(((-h, -h + 4), (h - 4, h))):
        lo, hi = seg(a, b)
        lo = [v + (0.6 if i != ax else 0) for i, v in enumerate(lo)]
        hi = [v - (0.6 if i != ax else 0) for i, v in enumerate(hi)]
        out.append(bx('%s_cap%d' % (name, k), lo, hi, M['steel'], coll, parent, bevel=1.2))
    # rear connector boss
    loc = list(center)
    loc[ax] += direction * (h + 2.5)
    out.append(C.cyl(name + '_boss', 6.0, 5.0, tuple(loc), axis, M['steel'], coll, verts=24, parent=parent))
    return out


def fau_glass(name, coll, parent, M, end_x, L=FAU_L, W=FAU_W, H=FAU_H, angle=8.0, z=0.0):
    """FAU at bench scale: glass V-groove substrate + shorter glass lid, end face at x = end_x polished
    at `angle` deg about Y; 8 fibre cores as faint lines; local origin at the end-face centre."""
    obs = []
    t = math.tan(math.radians(angle))
    for nm, z0, z1, l in (('sub', -H / 2, -0.25, L), ('lid', 0.25, H / 2, L * 0.75)):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co = Vector(((v.co.x + 0.5) * l, v.co.y * W, z0 + (v.co.z + 0.5) * (z1 - z0)))
            if v.co.x < 1e-6:
                v.co.x += v.co.z * t
        ob = C._bm_object('%s_%s' % (name, nm), bm, M['glass_frost' if nm == 'sub' else 'glass'], coll)
        bv = ob.modifiers.new('bevel', 'BEVEL')
        bv.width = 0.15
        bv.segments = 2
        ob.location = (end_x, 0, z)
        ob.parent = parent
        obs.append(ob)
    # 8 fibres lying in the grooves between substrate and lid (pale cladding), visible through the glass
    for k in range(8):
        y = (k - 3.5) * 0.75
        ob = C.cyl('%s_fib%d' % (name, k), 0.22, L - 0.4, (end_x + L / 2 + 0.2, y, z), 'X', M['fibre'], coll, verts=10)
        ob.parent = parent
    return obs


def ribbon(name, coll, parent, M, pts, width, normal=(0, 0, 1), mat=None):
    path = C.catmull([Vector(p) for p in pts], 10)
    bm = C.ribbon_bm(path, width, normal)
    ob = C._bm_object(name, bm, mat or M['ribbon'], coll)
    sol = ob.modifiers.new('thick', 'SOLIDIFY')
    sol.thickness = 0.5
    ob.parent = parent
    return ob


def outline_bm(w, h, lw, bracket=0.0):
    """Rectangle outline (w x h, line width lw) in XY around the origin; bracket > 0: corner brackets
    only, each arm `bracket` long. UV.x = 1 everywhere."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')

    def quad(x0, y0, x1, y1):
        vs = [bm.verts.new((x0, y0, 0)), bm.verts.new((x1, y0, 0)), bm.verts.new((x1, y1, 0)), bm.verts.new((x0, y1, 0))]
        f = bm.faces.new(vs)
        for lp in f.loops:
            lp[uv].uv = (1.0, 0.0)
    hw, hh = w / 2, h / 2
    if bracket:
        b = bracket
        for sx in (-1, 1):
            for sy in (-1, 1):
                x0, y0 = sx * hw, sy * hh
                # horizontal arm
                quad(min(x0, x0 - sx * b), min(y0, y0 - sy * lw), max(x0, x0 - sx * b), max(y0, y0 - sy * lw))
                # vertical arm
                quad(min(x0, x0 - sx * lw), min(y0 - sy * lw, y0 - sy * b), max(x0, x0 - sx * lw), max(y0 - sy * lw, y0 - sy * b))
    else:
        quad(-hw, -hh, hw, -hh + lw)
        quad(-hw, hh - lw, hw, hh)
        quad(-hw, -hh + lw, -hw + lw, hh - lw)
        quad(hw - lw, -hh + lw, hw, hh - lw)
    return bm


# ------------------------------------------------------------------ the bench
class Bench:
    """Builds the bench under `root` (mm). Options pick the parts each shot needs."""

    def __init__(self, coll, M, root, base=True, carrier=True, column=False, nest=False, probe=False,
                 outlines=False, glints=True, detail=True, column_glow=False, ribbon_w=6.0, ribbon_mat=None, grip_scale=1.0):
        self.coll, self.M, self.root = coll, M, root
        self.grip_scale = grip_scale
        self.glint_mats = {}
        E = lambda nm, par: C.parent_keep(C.new_empty(nm, coll), par)
        self.X_e = E('X_e', root)
        self.Y_e = E('Y_e', self.X_e)
        self.Z_e = E('Z_e', self.Y_e)
        self.TX_e = E('TX_e', self.Z_e)
        self.TY_e = E('TY_e', self.TX_e)
        self.TZ_e = E('TZ_e', self.TY_e)
        self.parts = []          # objects for framing
        if base:
            self.parts.append(bx('base_plate', (-115, -75, -12), (125, 75, 0), M['base'], coll, root, bevel=1.0))
        self.carrier_e = None
        if carrier:
            self._carrier(detail)
        self._stack(base, detail, glints)
        self.fau_e = C.parent_keep(C.new_empty('FAU_e', coll), self.TZ_e)
        self.fau_e.location = P0
        self.fau_e.scale = (grip_scale,) * 3
        self.fau = fau_glass('FAU', coll, self.fau_e, M, 0.0)
        self.fau_ribbon = ribbon('FAU_ribbon', coll, self.fau_e, M,
                                 [(FAU_L - 0.5, 0, 0.6), (FAU_L + 12, 0, 1.2), (FAU_L + 28, 0, 7), (FAU_L + 40, 0, 20),
                                  (FAU_L + 45, 0, 36), (FAU_L + 46, 0, 50)], ribbon_w, normal=(0, 0, 1), mat=ribbon_mat)
        self.nest_e = None
        if nest:
            self._nest()
        self.column = None
        if column:
            self._column(glow=column_glow)
        self.probe_e = None
        if probe:
            self._probe()
        self.outl = []
        if outlines:
            self._outlines()

    # -------------------------------------------------------------- carrier (left)
    def _carrier(self, detail):
        M, coll, root = self.M, self.coll, self.root
        # pneumatic slide body (fixed) + table (moves along Y in S3)
        self.parts.append(bx('slide_body', (-85, -45, 0), (-55, 45, 10), M['black'], coll, root))
        bx('slide_rail_glint', (-85.2, -44, 6), (-84.6, 44, 7.5), self._glint('Y_carrier'), coll, root, bevel=0)
        ce = C.parent_keep(C.new_empty('carrier_e', coll), root)
        self.carrier_e = ce
        bx('slide_table', (-84, -20, 10), (-56, 20, 15), M['black'], coll, ce)
        self.parts.append(bx('carrier_post', (-85, -15, 15), (-55, 15, 100), M['black'], coll, ce, bevel=1.0))
        bx('carrier_plate', (-100, -23, 100), (-40, 23, 105), M['steel'], coll, ce, bevel=0.6)
        self.board = bx('board', (-90, -17, 105), (-40, 17, 107), M['pcb'], coll, ce, bevel=0.3)
        self.chip = bx('chip', (-54, -5, 107), (-40, 5, 109), M['silicon'], coll, ce, bevel=0.15)
        for k, y in enumerate((-20.5, 20.5)):
            bx('clamp%d' % k, (-80, y - 3, 105), (-70, y + 3, 110), M['black'], coll, ce, bevel=0.6)
            C.cyl('clamp_screw%d' % k, 1.6, 1.2, (-75, y, 110.6), 'Z', M['steel'], coll, verts=16, parent=ce)
        if detail:
            # a few blank dark components and gold pads on the board (no markings)
            bx('board_ic', (-82, -9, 107), (-66, 7, 108.6), M['comp'], coll, ce, bevel=0.3)
            for k in range(6):
                bx('board_cap%d' % k, (-62 + 3.2 * k, -14, 107), (-60.4 + 3.2 * k, -12.8, 107.9), M['ceramic'], coll, ce, bevel=0.1)
            for k in range(7):
                bx('board_pad%d' % k, (-58.5, -4.5 + 1.5 * k, 107), (-56.5, -3.7 + 1.5 * k, 107.08), M['gold'], coll, ce, bevel=0)
            bx('chip_pad', (-53.5, -4.6, 109), (-52.2, 4.6, 109.05), M['gold'], coll, ce, bevel=0)

    # -------------------------------------------------------------- the 6-axis stack (right)
    def _stack(self, base, detail, glints):
        M, coll = self.M, self.coll
        root, X, Y, Z, TX, TY, TZ = self.root, self.X_e, self.Y_e, self.Z_e, self.TX_e, self.TY_e, self.TZ_e
        sx = STACK_X
        # X stage (approach): body on the base plate, carriage, motor at +X
        self.parts.append(bx('x_body', (-25, -30, 0), (115, 30, 22), M['black'], coll, root, bevel=1.0))
        bx('x_guide_l', (-23, -27, 22), (113, -21, 24), M['steel'], coll, root, bevel=0.4)
        bx('x_guide_r', (-23, 21, 22), (113, 27, 24), M['steel'], coll, root, bevel=0.4)
        bx('x_coupling', (115, -16, 4), (123, 16, 20), M['black'], coll, root, bevel=0.8)
        self.parts += stepper('x_motor', coll, root, M, (143, 0, 11), 'X', 40, 42, 1)
        if glints:
            bx('x_glint', (-22, -30.4, 20.0), (112, -29.8, 21.5), self._glint('X'), coll, root, bevel=0)
        bx('x_carriage', (sx - 30, -30, 24), (sx + 30, 30, 32), M['black'], coll, X, bevel=0.8)
        # Y stage (lateral) along Y, motor at the far (+Y) end
        bx('y_body', (sx - 30, -42, 32), (sx + 30, 52, 52), M['black'], coll, X, bevel=1.0)
        bx('y_guide_l', (sx - 27, -40, 52), (sx - 21, 50, 54), M['steel'], coll, X, bevel=0.4)
        bx('y_guide_r', (sx + 21, -40, 52), (sx + 27, 50, 54), M['steel'], coll, X, bevel=0.4)
        bx('y_coupling', (sx - 14, 52, 36), (sx + 14, 58, 50), M['black'], coll, X, bevel=0.6)
        stepper('y_motor', coll, X, M, (sx, 76, 43), 'Y', 36, 36, 1)
        if glints:
            bx('y_glint', (sx - 30.4, -40, 50.0), (sx - 29.8, 50, 51.5), self._glint('Y'), coll, X, bevel=0)
        bx('y_carriage', (sx - 30, -16, 54), (sx + 30, 46, 63), M['black'], coll, Y, bevel=0.8)
        # Z stage: vertical plate at the back, carriage on its front, motor on top
        bx('z_plate', (sx - 30, 32, 63), (sx + 30, 46, 172), M['black'], coll, Y, bevel=1.0)
        for k, gx_ in enumerate((-17, 13)):
            bx('z_guide%d' % k, (sx + gx_, 30, 66), (sx + gx_ + 4, 32, 168), M['steel'], coll, Y, bevel=0.3)
        bx('z_coupling', (sx - 14, 33, 172), (sx + 14, 45, 178), M['black'], coll, Y, bevel=0.6)
        stepper('z_motor', coll, Y, M, (sx, 39, 196), 'Z', 36, 36, 1)
        if glints:
            bx('z_glint', (sx - 30.4, 31.8, 66), (sx - 29.8, 32.4, 168), self._glint('Z'), coll, Y, bevel=0)
        bx('z_carriage', (sx - 25, 20, 70), (sx + 25, 32, 120), M['black'], coll, Z, bevel=0.8)
        # theta-x: manual tilt plate bolted to the carriage front, knurled micrometer knob toward the camera
        bx('tx_plate', (sx - 25, -20, 77), (sx + 25, 20, 89), M['black'], coll, TX, bevel=0.8)
        bx('tx_bracket', (sx - 25, 17, 70), (sx + 25, 20, 89), M['black'], coll, TX, bevel=0.5)
        C.cyl('tx_knob_barrel', 4.0, 8.0, (sx - 8, -24, 83), 'Y', M['steel'], coll, verts=24, parent=TX)
        C.cyl('tx_knob', 5.0, 18.0, (sx - 8, -37, 83), 'Y', M['knurl'], coll, verts=40, parent=TX)
        # theta-y goniometer: base on TX; cradle top + side motor rotate with TY (eucentric)
        bx('ty_base', (sx - 25, -20, 89), (sx + 25, 20, 99), M['black'], coll, TX, bevel=0.8)
        self._cradle(sx, TY)
        stepper('ty_motor', coll, TY, M, (sx + 39, 0, 100), 'X', 24, 28, 1)
        if glints:
            self._arc_glint('ty_glint', sx, TX)
        # theta-z rotary: body on the cradle, platter + arm rotate with TZ
        C.cyl('tz_body', 25.0, 10.0, (sx, 0, 116), 'Z', M['black'], coll, verts=64, parent=TY, bevel=0.8)
        bx('tz_motor', (sx + 18, -10, 111), (sx + 36, 10, 121), M['black_satin'], coll, TY, bevel=1.0)
        if glints:
            m = self._glint('TZ')
            C.torus('tz_glint', 25.1, 0.55, (sx, 0, 120.5), 'Z', m, coll, major=96, minor=8, parent=TY)
        C.cyl('tz_platter', 22.0, 6.0, (sx, 0, 124), 'Z', M['black'], coll, verts=64, parent=TZ, bevel=0.6)
        for k in range(6):
            a = 2 * math.pi * k / 6 + 0.3
            C.cyl('tz_screw%d' % k, 1.4, 0.8, (sx + 17 * math.cos(a), 17 * math.sin(a), 127.4), 'Z', M['steel'], coll,
                  verts=12, parent=TZ)
        # arm reaching -X to the gripper above the FAU. The gripper group (gripper, screws, fingers) and the FAU
        # scale about the FAU end face P0 by grip_scale (stack: 1.3, REVIEW2 item 9; not to scale)
        gs = self.grip_scale
        gx = P0.x + FAU_L / 2 + 9.0      # gripper over the rear half: the end face and the gap stay visible
        ge = C.parent_keep(C.new_empty('grip_e', coll), TZ)
        ge.location = P0
        ge.scale = (gs, gs, gs)
        self.grip_e = ge
        q = lambda v: (v[0] - P0.x, v[1] - P0.y, v[2] - P0.z)
        self.arm = bx('arm', (P0.x + gs * (gx + 6 - P0.x), -5, 126), (sx + 12, 5, 136), M['black'], coll, TZ, bevel=1.0)
        bx('gripper', q((gx - 8.25, -6, 117.5)), q((gx + 8.25, 6, 137)), M['black'], coll, ge, bevel=1.4)
        for k, (yy, zz) in enumerate(((-6.2, 132), (-6.2, 122), (6.2, 132))):
            C.cyl('grip_screw%d' % k, 1.0, 0.6, q((gx - 4.5 + 9 * (k % 2), yy, zz)), 'Y', M['steel'], coll, verts=12, parent=ge)
        self.fingers = []
        for k, s_ in enumerate((-1, 1)):
            fe = C.parent_keep(C.new_empty('finger_e%d' % k, coll), ge)
            bx('finger%d' % k, q((gx - 7.5, -1.0, 107.4)), q((gx - 5.0, 1.0, 117.8)), M['steel'], coll, fe, bevel=0.3)
            fe['side'] = s_
            self.fingers.append(fe)
        self.gx = gx

    def _cradle(self, sx, parent):
        """Goniometer cradle: a block whose underside is an arc about the FAU axis (looks curved)."""
        M, coll = self.M, self.coll
        R0 = AXIS_Z - 99.0 + 30.0
        bm = bmesh.new()
        prof = []
        n = 12
        for i in range(n + 1):
            a = math.radians(-14 + 28 * i / n)
            prof.append((sx + (R0 + 0) * math.sin(a) * 0.0 + (-25 + 50 * i / n), 99 + 2.0 * (1 - math.cos(a)) * 6))
        top = [(sx + 25, 111), (sx - 25, 111)]
        poly = prof + top
        vs_f = [bm.verts.new((x, -20, z)) for x, z in poly]
        vs_b = [bm.verts.new((x, 20, z)) for x, z in poly]
        bm.faces.new(vs_f)
        bm.faces.new(list(reversed(vs_b)))
        k = len(poly)
        for i in range(k):
            j = (i + 1) % k
            bm.faces.new((vs_f[i], vs_b[i], vs_b[j], vs_f[j]))
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        ob = C._bm_object('ty_cradle', bm, M['black'], coll)
        bv = ob.modifiers.new('bevel', 'BEVEL')
        bv.width = 0.8
        bv.segments = 2
        bv.limit_method = 'ANGLE'
        ob.parent = parent
        for p in ob.data.polygons:
            p.use_smooth = True
        ob.data.set_sharp_from_angle(angle=math.radians(40))
        return ob

    def _arc_glint(self, name, sx, parent):
        pts = [Vector((sx - 24 + 48 * i / 16, -20.4, 99.6 + 0.0 * i)) for i in range(17)]
        bm = C.ribbon_bm(pts, 1.5, normal=(0, -1, 0))
        ob = C._bm_object(name, bm, self._glint('TY'), self.coll)
        ob.parent = parent
        return ob

    def _glint(self, axis):
        if axis not in self.glint_mats:
            m = C.mat_emit('Glint ' + axis, CYAN_LINE, 9.0)
            C.set_ctrl(m, 'CTRL_level', 0.0)
            self.glint_mats[axis] = m
        return self.glint_mats[axis]

    # -------------------------------------------------------------- load-cycle extras
    def _nest(self):
        M, coll, root = self.M, self.coll, self.root
        ne = C.parent_keep(C.new_empty('nest_e', coll), root)
        self.nest_e = ne
        # FAU centre in the nest (pick pose): P0 + NEST_OFF (end face) ; nest block around the FAU's lower part
        c = P0 + NEST_OFF + Vector((FAU_L / 2, 0, 0))
        zb = c.z - FAU_H / 2
        M = dict(M)
        M['black'] = self.m_nest = C.mat_pbr('Nest black', (0.03, 0.032, 0.036), metal=0.5, rough=0.38, fade='holdout')          # FAU bottom = nest top; two end lips locate the FAU, fingers reach its sides
        bx('nest_block', (c.x - 12, c.y - 8, zb - 7), (c.x + 12, c.y + 8, zb), M['black'], coll, ne, bevel=0.6)
        for k, sgn in enumerate((-1, 1)):
            x0 = c.x + sgn * (FAU_L / 2 + 0.3)
            x1 = c.x + sgn * (FAU_L / 2 + 2.6)
            bx('nest_lip%d' % k, (min(x0, x1), c.y - 5, zb - 0.5), (max(x0, x1), c.y + 5, zb + 1.6), M['black'], coll, ne, bevel=0.4)
        bx('nest_post', (c.x - 5, c.y - 5, 0), (c.x + 5, c.y + 5, zb - 7), M['black'], coll, ne, bevel=0.6)

    def _column(self, glow=False):
        """Down-looking camera: slim tube lens (d 14, not to scale) with two steel bands, a ring light whose
        glowing diffuser ring faces the camera, and a soft pool of light on the board. Everything above
        COL_FADE fades out (alpha gradient), so nothing is cut by the frame top or the patch edge."""
        M, coll, root = self.M, self.coll, self.root
        cx, cy = -47.0, 0.0
        ce = C.parent_keep(C.new_empty('column_e', coll), root)
        self.column = ce
        fade_mats = {}
        s, z_root = root.scale.z, root.location.z

        def fm(key):
            if key not in fade_mats:
                src = M[key].copy()
                C.mat_fade_axis(src, 'Z', a=z_root + COL_FADE[0] * s, b=z_root + COL_FADE[1] * s, coord='World')
                fade_mats[key] = src
            return fade_mats[key]
        self.fade_mat = fm
        z0 = RING_Z
        if 'satin' not in M:
            M['satin'] = C.mat_pbr('Lens satin anodised', (0.05, 0.052, 0.058), metal=0.6, rough=0.32, rough_var=0.04, noise_scale=0.6)
        C.cyl('lens_tip', 7.6, 4.0, (cx, cy, z0 + 2.0), 'Z', M['satin'], coll, verts=48, parent=ce, bevel=0.6)
        C.cyl('lens_tube', 7.0, 60.0, (cx, cy, z0 + 34.0), 'Z', fm('satin'), coll, verts=48, parent=ce, bevel=0.4)
        C.cyl('lens_band', 7.4, 1.6, (cx, cy, z0 + 6.5), 'Z', M['steel'], coll, verts=48, parent=ce, bevel=0.3)
        C.cyl('lens_band2', 7.4, 1.6, (cx, cy, z0 + 13.5), 'Z', fm('steel'), coll, verts=48, parent=ce, bevel=0.3)
        # ring light: thin housing + a glowing diffuser torus that protrudes below / outside it
        hs = C.tube_mesh('ring_light_housing', 11.0, 8.2, 2.2, coll, M['satin'], seg=64, axis='Z')
        hs.location = (cx, cy, z0 + 1.7)
        C.parent_keep(hs, ce)
        self.ring = C.torus('ring_light', 10.3, 1.25, (cx, cy, z0 + 0.1), 'Z', M['ring_light'], coll, major=72, minor=12, parent=ce)
        C.emitter_only(self.ring, glossy=False)       # not mirrored by the polished chip (it turned tan)
        self.m_ring_glow = self.m_ring_edge = None
        if glow:
            # REVIEW2 item 2: the white diffuser vanishes on the light page; a thin cool #8ce6ed line on its inner
            # and outer rims + a soft gaussian glow band around it make the ring read as ON on both pages
            self.m_ring_edge = C.mat_line('Ring light edge', (0.27, 0.80, 0.85), 2.2, alpha=0.9)
            for k, rr in enumerate((10.3 - 1.25, 10.3 + 1.25)):
                e = C.torus('ring_edge%d' % k, rr, 0.24, (cx, cy, z0 + 0.1), 'Z', self.m_ring_edge, coll, major=96, minor=8, parent=ce)
                C.emitter_only(e, glossy=False)
            self.m_ring_glow = mat_ring_glow('Ring light glow', 10.3, 2.6)
            bm = bmesh.new()
            bmesh.ops.create_circle(bm, cap_ends=True, segments=96, radius=17.0)
            g = C._bm_object('ring_glow', bm, self.m_ring_glow, coll)
            g.location = (cx, cy, z0 - 0.4)
            C.parent_keep(g, ce)
            C.emitter_only(g, glossy=False)
        for k, a in enumerate((0.0, math.pi)):
            bx('ring_spoke%d' % k, (cx + 7.6 * math.cos(a) - 1.0, cy - 1.0, z0 - 0.2), (cx + 8.6 * math.cos(a) + 1.0, cy + 1.0, z0 + 1.6),
               M['satin'], coll, ce, bevel=0.3)
        # soft neutral pool on the board under the lens (the ring light is ON)
        sp = bpy.data.lights.new('ring_pool', 'SPOT')
        sp.energy = 0.0
        sp.color = (0.93, 0.96, 1.0)
        sp.spot_size = math.radians(104 if glow else 52)
        sp.spot_blend = 0.9
        sp.shadow_soft_size = 0.9
        so = bpy.data.objects.new('ring_pool', sp)
        coll.objects.link(so)
        so.parent = root
        so.location = (cx, cy, z0 - 2.0)
        so.visible_camera = False
        self.ring_pool = so

    def _probe(self):
        M, coll, root = self.M, self.coll, self.root
        pe = C.parent_keep(C.new_empty('probe_e', coll), root)
        self.probe_e = pe
        px, py = PROBE_XY
        C.cyl('probe_body', 2.6, 12.0, (px, py, 132.5), 'Z', M['satin'], coll, verts=32, parent=pe, bevel=0.4)
        C.cyl('probe_rod', 1.1, 40.0, (px, py, 158.5), 'Z', self.fade_mat('steel'), coll, verts=16, parent=pe)
        C.cyl('probe_pin', 0.6, 7.5, (px, py, 122.75), 'Z', M['chrome'], coll, verts=16, parent=pe)
        C.cyl('probe_tip', 0.05, 2.0, (px, py, 118.0), 'Z', M['chrome'], coll, verts=16, r2=0.6, parent=pe)
        self.probe_rest_gap = 10.0   # tip height above the board top at rest (mm)
        pm = C.mat_line('Probe pulse', CYAN_LINE, 8.0)
        self.m_pulse = pm
        self.pulse = C.torus('probe_pulse', 1.0, 0.09, (px, py, 107.05), 'Z', pm, coll, major=64, minor=6)
        self.pulse.parent = self.carrier_e
        self.pulse.matrix_parent_inverse = Matrix.Identity(4)

    def _outlines(self):
        M, coll = self.M, self.coll
        self.m_out = C.mat_line('Vision outline', (0.07, 0.68, 0.80), 7.5)
        self.m_out_f = C.mat_line('Vision outline faint', CYAN_LINE, 3.0, alpha=0.35)
        lw = 0.62
        # chip top face 14 x 10 (child of the carrier)
        self.outl = []
        for nm, par, ctr, w, h in (('chip', self.carrier_e, (-47.0, 0.0, 109.12), 14.0, 10.0),
                                   ('fau', self.fau_e, (FAU_L / 2, 0.0, FAU_H / 2 + 0.12), FAU_L + 0.6, FAU_W + 0.6)):
            e = C.parent_keep(C.new_empty('outl_%s_e' % nm, coll), par)
            e.location = ctr
            br = C._bm_object('outl_%s_br' % nm, outline_bm(w, h, lw, bracket=min(w, h) * 0.28), self.m_out, coll)
            C.parent_keep(br, e)
            fl = C._bm_object('outl_%s_full' % nm, outline_bm(w, h, lw * 0.7), self.m_out_f, coll)
            C.parent_keep(fl, e)
            self.outl.append(e)

    # -------------------------------------------------------------- posing
    def pose(self, x=0.0, y=0.0, z=0.0, ty=0.0, tz=0.0, grip=1.0, carrier_y=0.0):
        """Offsets (mm, degrees) from the rest pose. grip 1 = closed on the FAU, 0 = open."""
        self.X_e.location = (x, 0, 0)
        self.Y_e.location = (0, y, 0)
        self.Z_e.location = (0, 0, z)
        piv = P0
        T = Matrix.Translation(piv)
        Ti = Matrix.Translation(-piv)
        self.TY_e.matrix_basis = T @ Matrix.Rotation(math.radians(ty), 4, 'Y') @ Ti
        self.TZ_e.matrix_basis = T @ Matrix.Rotation(math.radians(tz), 4, 'Z') @ Ti
        for fe in self.fingers:
            fe.location = (0, fe['side'] * (5.0 + 3.0 * (1.0 - grip)), 0)
        if self.carrier_e is not None:
            self.carrier_e.location = (0, carrier_y, 0)

    def set_glints(self, levels):
        for k, m in self.glint_mats.items():
            C.set_ctrl(m, 'CTRL_level', levels.get(k, 0.0))


RING_Z = 134.0                            # ring-light / lens tip height (mm; chip top at 109)
COL_FADE = (147.0, 158.0)                 # the column, probe rod fade out between these heights (mm)
LOAD_LENS = 85.0                          # load camera lens (50 in the brief: the close camera blew the column up)
NEST_OFF = Vector((14.0, -16.0, 0.0))    # FAU end-face position in the nest relative to P0 (mm; REVIEW2 item 2: inward)
PROBE_XY = (-63.0, 9.0)
LOAD_POOL = 900.0                         # ring-light pool (spot under the ring, 104 deg cone)
NEST_SINK = 27.0                          # REVIEW3: the empty nest sinks this far (mm) through its fade after the pick
                                          # (final audit: 18 -> 27, linear over 62-68 = 4.5 mm per frame: through the
                                          # tilted floor the block's back-top edge is 16.5 mm above its front-bottom
                                          # edge along the plane normal, so it is gone at 26.5 mm; at 67 a thin back
                                          # strip with the lips is left, at 68 nothing)
# final audit ("empty FAU nest pops out"): the nest's floor fade is no longer horizontal. A horizontal floor drops the
# whole top plate in one frame whatever the speed (a level plate crosses a level band at once). The floor is now a
# plane through the block's front-bottom edge that CONTAINS the load camera's view direction (tilted about +X by
# NEST_FLOOR[0] deg; the view from the nest at 62-68 is az -32 / el 42, so the plane through X and the view is at
# 47 deg): on screen it is a FIXED line along the block's front edge, and the sinking nest slides down behind it
# like a stage lowered below a table edge; the top plate goes from front to back over several frames.
# (tilt deg, band mm, margin mm: the block clears the band by the margin at sink 0, so 54-62 are unchanged)
NEST_FLOOR = (47.0, 1.5, 0.1)
# REVIEW3 item 1: object-axis fades (mm) of the load families and the safe rectangle (fractions of the frame width)
LOAD_FADE_W = {'X0': 6.0, 'Y0': 7.0, 'Y1': 7.0, 'Z1': 11.0, 'X1': 16.0, 'Z0': 16.0}   # REVIEW4 item 6: carrier X0 12 -> 6
LOAD_SAFE = (0.42, 0.31)
GRIP_RIGHT = -13.7                        # gripper body's +X face at the rest pose (mm)


LOAD_FW70 = 103.0                          # REVIEW4 item 9: 104 -> 103 (less camera move on 56-66, the busiest stretch)


def LOAD_KEYS(mm, dd):
    # REVIEW3 item 1: without the oval patch the parts must end inside the frame by their own fades, so the set is
    # framed wider (FW ~100 mm keeps the ring housing, the gripper body and the board's front edge whole) and the
    # push toward the chip / FAU gap is shorter (104 -> 96 mm over 70-80, mostly under the dissolve to micro)
    return [(54, (mm(-35, -10, 127), -25.0, 42.0, dd(100), LOAD_LENS)),
            (62, (mm(-39, -14, 120), -25.0, 42.0, dd(102), LOAD_LENS)),
            (70, (mm(-43, -9, 118), -25.0, 41.5, dd(LOAD_FW70), LOAD_LENS)),
            (80, (mm(-45, -6, 116), -25.0, 40.0, dd(96), LOAD_LENS))]


def glint_levels(offs_fn, f, peaks):
    """Speed of every axis (normalised by its peak speed) with a short afterglow."""
    out = {}
    for k, vmax in peaks.items():
        g = 0.0
        for j, w in ((0, 1.0), (1, 0.45), (2, 0.18)):
            v = C.velocity(lambda t: offs_fn(t)[k], f - j)
            g = max(g, w * v / vmax)
        out[k] = min(1.0, g) ** 0.8
    return out


def frame_objs(coll, skip=('glint', 'ribbon', 'cable', 'outl', 'pulse', 'lens_tube', 'cam_', 'probe_bracket', 'ring_')):
    return [o for o in coll.objects if o.type == 'MESH' and not o.hide_render and not any(k in o.name for k in skip)]


def peak_speeds(offs_fn, f0, f1, keys):
    pk = {}
    for k in keys:
        vm = 1e-6
        t = f0
        while t <= f1:
            vm = max(vm, C.velocity(lambda q: offs_fn(q)[k], t))
            t += 0.25
        pk[k] = vm
    return pk


# ------------------------------------------------------------------ shots
class BenchShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll, variant):
        super().__init__(coll)
        self.variant = variant
        M = materials()
        self.M = M
        self.root = C.new_empty('Bench_root_' + variant, coll)
        self.root.scale = (0.1, 0.1, 0.1)
        load = variant == 'load'
        pair = variant == 'pair'
        rib = None
        if load:
            # REVIEW2 item 2: the module-ribbon blue-grey, narrower, fading out within ~30 mm of the FAU
            rib = C.mat_fade_u(C.mat_pbr('Fibre ribbon load', (0.30, 0.38, 0.45), rough=0.4), 0.10, 0.40, invert=True)
        if variant == 'stack':
            # REVIEW2 item 9: the held FAU must read at 390 px: self-lit illustrative glass (pale cyan body, bright
            # rim; the same language as micro) instead of the clear refractive glass, plus the 1.3x gripper / FAU
            M['glass'] = C.mat_ill_glass('FAU glass stack', body=(0.62, 0.90, 0.96), base_alpha=0.30, rim_alpha=0.85,
                                         base_emit=0.45, rim_emit=1.6)
            M['glass_frost'] = C.mat_ill_glass('FAU substrate stack', body=(0.55, 0.82, 0.90), base_alpha=0.35, rim_alpha=0.85,
                                               base_emit=0.35, rim_emit=1.3)
        self.b = Bench(coll, M, self.root, base=not pair, carrier=not pair, column=load, nest=load, probe=load,
                       outlines=load, glints=True, column_glow=load, ribbon_w=(4.0 if load else 6.0), ribbon_mat=rib,
                       grip_scale=(1.3 if variant == 'stack' else 1.0))
        if load:
            self._float_load_set(M)
        self.cam = C.new_camera('Cam_' + variant, coll, 50)
        self.cam.data.clip_start = 1.0
        self.cam.data.clip_end = 4000
        sc = bpy.context.scene
        if variant == 'stack':
            self.peaks = peak_speeds(self.offs, 18, 39, ('X', 'Y', 'Z', 'TY', 'TZ'))
            self.b.pose(**self._pose_kw(18))
            bpy.context.view_layer.update()
            pts = C.bbox_points(frame_objs(coll))
            # REVIEW2 item 3: a MATCH dissolve. 18-22 the camera is the ext end camera mapped into this bench's space
            # (same az / el / lens, target and distance scaled from the interior bench root), so the stack bench sits
            # exactly where the interior bench is seen through the window; then one continuous fly-in (log distance)
            # to 78 % of the width by f32 and a slow drift to f39 (C.cam_spline_apply: no stop at 32)
            from stages import s1_ext as E
            te, aze, ele, de, lne = E.end_key(self.cam)
            loc_e, s_e = E.bench_root()
            k = self.root.scale.x / s_e
            tm = (Vector(te) - loc_e) * k + self.root.location
            t1, d1 = C.fit_view(sc, self.cam, pts, (0, 0, 8), -25, 20, 50, 0.11)
            self.b.pose(**self._pose_kw(39))
            bpy.context.view_layer.update()
            pts = C.bbox_points(frame_objs(coll))
            t2, d2 = C.fit_view(sc, self.cam, pts, (0, 0, 8), -26, 22, 50, 0.10)
            km = (tuple(tm), aze, ele, de * k, lne)
            self.K = [(18, km), (22, km), (32, (t1, -25.0, 20.0, d1, 50.0)), (39, (t2, -26.0, 22.0, d2, 50.0))]
            rig_c, rig_s, rot = Vector((0, 0, 7)), 14.0, -29.0
        elif variant == 'load':
            self.peaks = peak_speeds(self.offs_load, 54, 80, ('X', 'Y', 'Z', 'Y_carrier'))
            self.cam.data.lens = LOAD_LENS
            # f54 between the chip edge and the nest (the pick), then with the FAU to the chip under the lens,
            # f72-80 push toward the chip / FAU gap (FW 112 -> 72 mm). Lens 85, el 42: the lens tube reads as a
            # slim tube from the side and stays clear of the chip.
            mm = lambda x, y, z: (x * 0.1, y * 0.1, z * 0.1)
            dd = lambda fw: fw * 0.1 * LOAD_LENS / 36.0
            # REVIEW2 item 2: one continuous move (monotone cubic through the keys, C.cam_spline_apply): the
            # camera never stops mid-shot; the pick (nest moved inward) stays inside the inner 70 % of the patch
            self.K = LOAD_KEYS(mm, dd)
            rig_c, rig_s, rot = Vector((CHIP_X * 0.1, 0, 10)), 9.0, -25.0
        else:   # pair: stack at left, hexapod at right
            from stages import s2_hexapod
            self.root.location = (-13.0, 0, 0)
            self.hex_root = C.new_empty('Hex_root', coll)
            self.hex_root.scale = (0.1, 0.1, 0.1)
            self.hex_root.location = (15.0, 2.0, 0)
            self.hexa = s2_hexapod.Hexapod(coll, M, self.hex_root)
            self.b.pose(**self._pose_kw_pair(46))
            self.hexa.pose(0, 0)
            bpy.context.view_layer.update()
            pts = C.bbox_points(frame_objs(coll))
            t0, d0 = C.fit_view(sc, self.cam, pts, (0, 0, 8), -18, 18, 50, 0.12)
            t1, d1 = C.fit_view(sc, self.cam, pts, (0, 0, 8), -18, 18, 50, 0.10)
            self.K = [(46, (t0, -18.0, 18.0, d0, 50.0)), (58, (t1, -18.0, 18.0, d1, 50.0))]
            rig_c, rig_s, rot = Vector((0, 0, 8)), 20.0, -18.0
        # cyan / violet rims as edge accents only (REVIEW1 item 13: rim_k 0.6 flooded black side faces teal)
        rig = C.studio_rig(coll, tuple(rig_c), rig_s, k=0.42, prefix=variant + '_', rot_z=rot, rim_k=0.33,
                           back_k=(0.08 if variant == 'load' else 1.0))
        self.mask = None
        if variant == 'load':
            self._load_fades()
        if variant in ('stack', 'pair'):
            fl = C.shadow_floor(coll, -1.2 if variant == 'stack' else 0.0, size=600, name=variant + '_floor')
            if variant == 'stack':
                C.contact_shadow(coll, fl, (1.0, 0, 0), height=3.4, spot_w=1500.0, lift_w=8000.0, cone=58, soft=0.8, scale=9.0)
            else:
                C.contact_shadow(coll, fl, (0.0, 0, 0), height=3.4, spot_w=1300.0, lift_w=8000.0, cone=70, soft=0.8, scale=12.0)
        # REVIEW2 item 8: the cyan / violet rims skip the motor bodies (their flat satin faces read teal); edges of the
        # anodised parts keep the accent. One receiver collection per light, so the floor exclusion is kept here too.
        excl = bpy.data.collections.new(variant + '_NoRim')
        for ob in coll.objects:
            if ob.type == 'MESH' and ob.data.materials and ob.data.materials[0] is not None and \
                    (ob.data.materials[0].name.startswith('Motor black satin') or ob.name.endswith('_floor')):
                excl.objects.link(ob)
        for co in excl.collection_objects:
            co.light_linking.link_state = 'EXCLUDE'
        for k in ('cyan', 'violet'):
            rig[k].light_linking.receiver_collection = excl

    # ---- stack shot timing (mm / deg offsets from rest)
    def offs(self, f):
        return {'X': 12.0 - 12.0 * C.ramp(f, 21, 25), 'Y': -4.0 + 8.0 * C.ramp(f, 23, 27),
                'Z': -4.0 + 8.0 * C.ramp(f, 25, 29), 'TY': 3.0 * C.ramp(f, 28, 32), 'TZ': 4.0 * C.ramp(f, 30, 34)}

    def _pose_kw(self, f):
        o = self.offs(f)
        return dict(x=o['X'], y=o['Y'], z=o['Z'], ty=o['TY'], tz=o['TZ'], grip=1.0)

    def _pose_kw_pair(self, f):
        return dict(x=6.0, y=0.0, z=0.0, ty=0.0, tz=0.0, grip=1.0)

    # ---- load shot timing
    def offs_load(self, f):
        """Pick from the nest (above it at 54), descend 57-61, close 60-61, lift 61-63, carry to the chip 61-69."""
        n = NEST_OFF
        stop = Vector((-1.0, 0.0, 0.0))        # end pose: gap 2 mm
        carry = C.ramp(f, 61, 69)
        z = 10.0 * (1 - C.ramp(f, 57, 61)) + 10.0 * C.ramp(f, 61, 63) * (1 - carry)
        x = C.lerp(n.x, stop.x, carry)
        y = C.lerp(n.y, stop.y, carry)
        zz = z + C.lerp(n.z, stop.z, carry)
        return {'X': x, 'Y': y, 'Z': zz, 'Y_carrier': -40.0 * (1 - C.ramp(f, 56, 62))}

    def apply(self, f):
        b = self.b
        if self.variant == 'stack':
            b.pose(**self._pose_kw(f))
            b.set_glints(glint_levels(self.offs, f, self.peaks))
            C.cam_spline_apply(self.cam, f, self.K)
        elif self.variant == 'pair':
            b.pose(**self._pose_kw_pair(f))
            b.set_glints({})
            t = C.ramp(f, 49, 56)
            self.hexa.pose(6.0 * t, 15.0 * t)
            C.cam_keys_apply(self.cam, f, self.K)
        else:
            self.apply_load(f)

    def _float_load_set(self, M):
        """REVIEW2 item 2: the load set floats like micro. The base plate, the carrier slide, the X / Y stages
        and every stack body behind the gripper are hidden (the post / arm fades are set in _load_fades)."""
        # REVIEW3 item 3: the carrier post is hidden too (its downward fade read as grey smoke under the plate)
        hide = ('base_plate', 'slide_body', 'slide_rail_glint', 'slide_table', 'x_', 'y_', 'z_', 'tx_', 'ty_', 'tz_',
                'nest_post', 'carrier_post')
        for ob in self.coll.objects:
            if ob.type == 'MESH' and ob.name.startswith(hide):
                ob.hide_render = True

    def _family(self, ob):
        b = self.b
        p = ob
        while p is not None:
            if p is b.carrier_e:
                return 'carrier'
            if p is b.column or p is b.probe_e:
                return 'column'
            if p is b.nest_e:
                return 'nest'
            if p is b.TZ_e:
                return 'grip'
            p = p.parent
        return None

    def _load_fades(self):
        """REVIEW3 item 1: no screen-space patch (a dark oval porthole on the light page). Every part of the load set
        floats on the transparent page and fades along its own axis, one box fade per family in the bench frame
        (mm): the carrier (plate, board, chip, clamps, post) toward -X, the front / back and down the post; the
        lens column and probe upward; the gripper arm toward +X; the nest down (it sinks through its fade after the
        pick). Bounds per frame from LOAD_FADE / _fit_load (camera path). HOLDOUT on opaque parts where nothing
        sits behind them; the column and probe (in front of the board) and glass / glows mix with transparent."""
        # final audit: the nest's fade lives in its own tilted frame (NEST_FLOOR, nest_ref below)
        self.nest_ref = C.new_empty('nest_floor_ref', self.coll, parent=self.root)
        self.fg = {k: C.box_fade_group('FADE_load_' + k, self.nest_ref if k == 'nest' else self.root)
                   for k in ('carrier', 'column', 'grip', 'nest')}
        # (nothing sits behind the column top from this camera, so the column fades with HOLDOUT too: no grain)
        hold = {'carrier': True, 'column': True, 'grip': True, 'nest': True}
        soft_keys = ('glass', 'Glint', 'Ring light', 'Vision outline', 'Probe pulse', 'Lens', 'Satin steel')
        cache = {}
        for ob in self.coll.objects:
            if ob.type != 'MESH' or ob.hide_render:
                continue
            fam = self._family(ob)
            if fam is None:
                continue
            for i, m in enumerate(ob.data.materials):
                if m is None:
                    continue
                key = (fam, m.name)
                if key not in cache:
                    mc = m.copy()
                    mc.name = m.name + ' [%s]' % fam
                    soft = any(k in m.name for k in ('glass', 'Glint', 'Ring light', 'Vision outline', 'Probe pulse'))
                    C.apply_mask(mc, self.fg[fam], holdout=hold[fam] and not soft)
                    cache[key] = mc
                ob.data.materials[i] = cache[key]
        # per-frame CTRL materials now live in the copies: re-point the handles apply_load() drives
        M2 = lambda nm, fam: cache.get((fam, nm))
        self.M['ring_light'] = M2('Ring light', 'column') or self.M['ring_light']
        b = self.b
        b.m_ring_edge = M2('Ring light edge', 'column') or b.m_ring_edge
        b.m_ring_glow = M2('Ring light glow', 'column') or b.m_ring_glow
        b.m_nest = M2('Nest black', 'nest') or b.m_nest
        b.m_out = M2(b.m_out.name, 'carrier') or b.m_out
        b.m_out_f = M2(b.m_out_f.name, 'carrier') or b.m_out_f
        self.m_out_fau = (M2(self.b.m_out.name, 'grip'), M2(self.b.m_out_f.name, 'grip'))
        b.m_pulse = M2('Probe pulse', 'carrier') or b.m_pulse
        self.glint_copies = {k: [mm for (fam, nm), mm in cache.items() if nm == m.name] for k, m in b.glint_mats.items()}
        # static parts of the fades (mm): the carrier post fades downward; the nest has a narrow 'floor' it sinks
        # through (opaque or gone across the 1.5 mm band, never a translucent slab). Final audit: the floor is the
        # tilted plane of NEST_FLOOR through the block's front-bottom edge (nest_ref: X along the block, local Z = the
        # plane normal, up and back), the band starting NEST_FLOOR[1] + [2] below that edge
        zb = P0.z + NEST_OFF.z - FAU_H / 2
        nc = P0 + NEST_OFF + Vector((FAU_L / 2, 0, 0))
        self.nest_ref.location = (nc.x, nc.y - 8.0, zb - 7.0)
        self.nest_ref.rotation_euler = (-math.radians(NEST_FLOOR[0]), 0.0, 0.0)
        C.set_mask(self.fg['nest'], Z0=-(NEST_FLOOR[1] + NEST_FLOOR[2]), Z0W=NEST_FLOOR[1])
        self.nest_zb = zb
        self._build_load_fades()

    def _load_faces(self, f):
        """Front-facing test faces per family at frame f (bench mm, world-aligned)."""
        o = self.offs_load(f)
        cy = o['Y_carrier']
        car = []
        car += C.box_faces((-100, -23 + cy, 100), (-40, 23 + cy, 105), skip=('-z',))
        car += C.box_faces((-90, -17 + cy, 105), (-40, 17 + cy, 110.6), skip=('-z',))
        col = []
        col += C.box_faces((-58, -11, 132.5), (-36, 11, 175), skip=('-z',))
        col += C.box_faces((-65.6, 6.4, 116), (-60.4, 11.6, 175), skip=('-z',))
        dx, dy, dz = o['X'], o['Y'], o['Z']
        grp = []
        grp += C.box_faces((GRIP_RIGHT - 2.3 + dx, -5 + dy, 126 + dz), (72 + dx, 5 + dy, 136 + dz), skip=('-z',))
        return {'carrier': car, 'column': col, 'grip': grp}

    def _build_load_fades(self):
        """REVIEW3 item 1: per-family bounds solved along the camera path (C.FadeFit), smooth in time."""
        W = LOAD_FADE_W
        # order = priority: the carrier keeps its front / back edges before its far (-X) end grows; the gripper body
        # keeps its top before the arm grows toward +X
        search = {'carrier': {'Z0': (84.0, 84.0), 'Y0': (-12.0, -23.0 - W['Y0']), 'Y1': (12.0, 23.0 + W['Y1']),
                              'X0': (-62.0, -100.0 - W['X0'])},
                  'column': {'Z1': (141.0, COL_FADE[1])},
                  'grip': {'X1': (0.0, 1.0)}}        # per sample (follows the stack X offset), see place()
        self.load_tabs = {}
        for fam, se in search.items():
            fit = C.FadeFit([], se, safe=LOAD_SAFE, scale=self.root.scale.x, inset=0.3, uniform=False)

            def place(f, fam=fam, fit=fit):
                C.cam_spline_apply(self.cam, f, self.K)
                fit.faces = self._load_faces(f)[fam]
                if fam == 'grip':
                    # the gripper body stays whole (the camera frames it); the arm fades from the body's right face
                    # to X1 along its own length
                    xr = GRIP_RIGHT + self.offs_load(f)['X']
                    fit.search = {'X1': (xr + 4.0, xr + 86.0 + W['X1'])}
                return self.cam, {k: W[k] for k in fit.search}
            self.load_tabs[fam] = fit.table(place, 54.0, 80.0)

    def _apply_load_fades(self, f):
        W = LOAD_FADE_W
        for fam, tab in self.load_tabs.items():
            b = C.table_at(tab, f)
            ws = {k + 'W': W[k] for k in b}
            if fam == 'grip':
                ws['X1W'] = max(5.0, b['X1'] - (GRIP_RIGHT + self.offs_load(f)['X']) - 1.0)
            C.set_mask(self.fg[fam], **{k: v for k, v in b.items()}, **ws)

    def apply_load(self, f):
        b = self.b
        C.cam_spline_apply(self.cam, f, self.K)
        self._apply_load_fades(f)
        o = self.offs_load(f)
        grip = C.ramp(f, 60, 61)
        b.pose(x=o['X'], y=o['Y'], z=o['Z'], grip=grip, carrier_y=o['Y_carrier'])
        b.set_glints(glint_levels(self.offs_load, f, self.peaks))
        # FAU: in the nest until the fingers close, then carried by the gripper
        if f < 61:
            # world-fixed in the nest: undo the stack offset (FAU parented to TZ_e)
            b.fau_e.location = P0 + NEST_OFF - Vector((o['X'], o['Y'], o['Z']))
        else:
            b.fau_e.location = P0
        # REVIEW3 item 3: the empty nest no longer fades as a translucent block; it sinks through its own
        # world-fixed fade (opaque where it shows). Final audit ("empty FAU nest pops out"): a LINEAR sink over 62-68
        # instead of the eased 63-67 one (0 -> 1.9 -> 9 -> 16 mm on 63-66: a whole block on 64, a lone plate on 65,
        # gone on 66), through the tilted floor of NEST_FLOOR (_load_fades)
        sink = NEST_SINK * C.lin(f, 62, 68)
        b.nest_e.location = (0, 0, -sink)
        for ob in b.nest_e.children:
            ob.hide_render = sink >= NEST_SINK - 0.01 or ob.name.startswith('nest_post')
        # ring light: diffuser ring glows + a soft pool on the board
        rl = C.ramp(f, 59, 62)
        C.set_ctrl(self.M['ring_light'], 'CTRL_level', 0.75 * rl)
        C.set_ctrl(b.m_ring_edge, 'CTRL_level', rl)
        C.set_ctrl(b.m_ring_glow, 'CTRL_level', rl)
        b.ring_pool.data.energy = LOAD_POOL * rl
        # outlines: appear 60-64 (contract from 1.3x), fade 71-73
        lv = C.ramp(f, 60, 62) * (1 - C.ramp(f, 71, 73))
        s = 1.0 + 0.3 * (1 - C.ramp(f, 60, 64))
        for e in b.outl:
            e.scale = (s, s, 1)
        C.set_ctrl(b.m_out, 'CTRL_level', lv)
        C.set_ctrl(b.m_out_f, 'CTRL_level', lv)
        for mm in self.m_out_fau:
            if mm is not None:
                C.set_ctrl(mm, 'CTRL_level', lv)
        # probe: down 68.5-70, touch at 70, retract 70.6-74; one cyan ring pulse 70-73
        down = C.ramp(f, 68.5, 70) * (1 - C.ramp(f, 70.6, 74))
        b.probe_e.location = (0, 0, -b.probe_rest_gap * down)
        pt = C.clamp01((f - 70) / 3.0)
        r = 0.4 + 2.8 * C.smoothstep(pt)
        b.pulse.scale = (r, r, 1)
        C.set_ctrl(b.m_pulse, 'CTRL_level', (1 - pt) * (1.0 if f >= 70 else 0.0))


def build(coll, variant='stack', **kw):
    return BenchShot(coll, variant)
