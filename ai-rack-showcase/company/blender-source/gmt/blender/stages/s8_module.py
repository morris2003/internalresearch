"""Shot 'module' (S8, 158-180): the 1.6T SiPh transceiver module board (layout after the company
illustration, proc-14; realistic materials, no colour blocks, no labels). mm, PCB centre at origin,
+X right, +Y away from the camera, PCB top at z = 0.

PCB 64 x 30 x 1.0 green solder mask; DSP flip-chip die on an organic substrate at (-22, 2); top row
TIA (-6, 9.4) + PD (2.5, 9) + FAU glass block abutting the PD; bottom row ceramic substrate (5, -4.2)
with the SiPh die (-2.5, -2.7) + FAU abutting its +X edge; gold wire bonds; two flat 8-fibre ribbons
leave the FAUs in +X and fade out. f158-166 the two FAU-chip junctions glow soft cyan, fade 166-172.
示意 + 不按比例.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

CORE = (0.95, 0.99, 1.0)
HALO = (0.04, 0.58, 0.74)


def mat_si(name, base=(0.035, 0.04, 0.05), film=380.0, rough=0.14):
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, base, metal=0.4, rough=rough, spec=0.5)
    p.inputs['Thin Film Thickness'].default_value = film
    p.inputs['Thin Film IOR'].default_value = 1.45
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_ribbon(name, base=(0.17, 0.215, 0.26), stripe=(0.30, 0.37, 0.43), n=8):
    """Flat 8-fibre ribbon: blue-grey coating with n faint fibre stripes along it (UV.y across the width)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, base, rough=0.42, spec=0.4)
    uvn = N.new('ShaderNodeUVMap')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(uvn.outputs[0], sep.inputs[0])
    fr = C.mnode(N, L, 'ABSOLUTE', C.mnode(N, L, 'SUBTRACT', C.mnode(N, L, 'FRACT', C.mnode(N, L, 'MULTIPLY', sep.outputs['Y'], float(n))), 0.5))
    mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = 0.34
    mr.inputs['From Max'].default_value = 0.16
    L.new(fr, mr.inputs['Value'])
    cm = N.new('ShaderNodeMix'); cm.data_type = 'RGBA'
    cm.inputs['A'].default_value = (*base, 1)
    cm.inputs['B'].default_value = (*stripe, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', mr.outputs['Result'], 0.7), cm.inputs['Factor'])
    L.new(cm.outputs['Result'], p.inputs['Base Color'])
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def bond(name, coll, mat, p0, p1, h=0.9, r=0.025):
    p0, p1 = Vector(p0), Vector(p1)
    mid = (p0 + p1) / 2
    pts = [p0, p0 + Vector((0, 0, h * 0.8)) + (p1 - p0) * 0.15, mid + Vector((0, 0, h)), p1 + Vector((0, 0, h * 0.35)), p1]
    ob, _ = C.sweep_tube(name, coll, pts, r, mat, seg=8, n_per=6)
    return ob


class ModuleShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        M = {}
        # deep solder-mask green (REVIEW1 item 7: the coat mirrored the top strip into pastel mint)
        M['pcb'] = C.mat_pbr('Module PCB', (0.006, 0.048, 0.017), rough=0.45, spec=0.22, coat=0.06, coat_rough=0.25, bump=0.04,
                             bump_dist=0.01, noise_scale=6.0)
        M['gold'] = C.mat_pbr('Module gold', (0.95, 0.70, 0.36), metal=1.0, rough=0.25)
        M['organic'] = C.mat_pbr('Module organic substrate', (0.06, 0.07, 0.065), rough=0.45)
        M['die'] = mat_si('Module DSP die')
        M['grey_si'] = mat_si('Module TIA die', base=(0.16, 0.17, 0.19), film=0.0, rough=0.2)
        M['pd'] = mat_si('Module PD', base=(0.10, 0.09, 0.12), film=300.0, rough=0.15)
        M['ceramic'] = C.mat_pbr('Module ceramic', (0.20, 0.19, 0.175), rough=0.55)   # warm grey: separates from #f3f5f9
        M['glass'] = C.mat_clear('Module FAU glass', alpha=0.05, gloss=0.5, rough=0.06, edge=0.25)
        M['ribbon'] = C.mat_fade_u(mat_ribbon('Module ribbon'), 0.55, 1.0, invert=True)
        M['passive'] = C.mat_pbr('Module passive', (0.55, 0.52, 0.45), rough=0.4)
        M['passive_end'] = C.mat_pbr('Module passive end', (0.70, 0.71, 0.72), metal=1.0, rough=0.3)
        M['fibre'] = C.mat_pbr('Module fibre', (0.80, 0.86, 0.90), rough=0.25, coat=0.6)
        # junction glow: a thin emissive line along each FAU-chip interface + a small saturated halo
        # REVIEW2 item 7: visible at 390 px: a camera-facing gaussian halo ~1.2 % of the frame width + a brighter line
        self.m_glow = C.mat_glow_gauss('Module junction halo', core=(0.55, 0.95, 1.0), halo=HALO, strength=7.0, sigma=0.55,
                                       core_sigma=0.16)
        self.m_line = C.mat_emit('Module junction line', (0.35, 0.90, 1.0), 14.0, fade_edges=0.35)
        bx = lambda nm, lo, hi, m, bev=0.08: C.box_minmax(nm, lo, hi, M[m], coll, bevel=bev)
        self.parts = []
        self.parts.append(bx('pcb', (-32, -15, -1.0), (32, 15, 0.0), 'pcb', 0.2))
        # gold edge fingers on the left edge, plain
        for k in range(9):
            y = -12 + 3.0 * k
            bx('finger%d' % k, (-31.6, y - 0.9, 0.0), (-28.0, y + 0.9, 0.03), 'gold', 0.0)
        # DSP
        bx('dsp_sub', (-30, -6, 0.0), (-14, 10, 1.0), 'organic', 0.1)
        bx('dsp_die', (-29, -5, 1.0), (-15, 9, 1.8), 'die', 0.08)
        for k in range(8):
            a = k % 4
            x = -29.5 + 15 * (k // 4)
            bx('dsp_cap%d' % k, (x - 0.0 + (0 if k < 4 else 0), -5 + 4.0 * a, 1.0), (x + 0.6, -4.2 + 4.0 * a, 1.35), 'passive', 0.04)
        for k in range(6):
            x = -12.5 + 1.6 * k
            bx('cap%d' % k, (x, -13.2, 0.0), (x + 1.0, -12.5, 0.5), 'passive', 0.05)
            bx('cap%d_e0' % k, (x - 0.05, -13.25, 0.0), (x + 0.22, -12.45, 0.52), 'passive_end', 0.02)
            bx('cap%d_e1' % k, (x + 0.78, -13.25, 0.0), (x + 1.05, -12.45, 0.52), 'passive_end', 0.02)
        # top row: TIA, PD, FAU
        bx('tia', (-10, 6.4, 0.0), (-2, 12.4, 0.5), 'grey_si', 0.05)
        bx('pd', (1.0, 6.5, 0.0), (4.0, 11.5, 0.5), 'pd', 0.04)
        self.fau_top = bx('fau_top', (4.0, 6.0, 0.0), (14.0, 12.0, 2.5), 'glass', 0.08)
        for k in range(5):
            y = 7.2 + 1.1 * k
            bx('tia_pad%d' % k, (-9.8, y - 0.25, 0.5), (-9.2, y + 0.25, 0.52), 'gold', 0.0)
            bx('dsp_pad%d' % k, (-14.0 + 0.3, y - 0.25 - 2.0, 0.0), (-13.2 + 0.3, y + 0.25 - 2.0, 0.03), 'gold', 0.0)
            bond('bond_t%d' % k, coll, M['gold'], (-9.5, y, 0.52), (-13.1, y - 2.0, 0.03), h=0.9)
        # bottom row: ceramic substrate, SiPh die, FAU
        bx('cer', (-11.5, -12.2, 0.0), (21.5, 3.8, 0.8), 'ceramic', 0.1)
        bx('siph', (-10.0, -7.2, 0.8), (5.0, 1.8, 1.5), 'die', 0.06)
        self.fau_bot = bx('fau_bot', (5.0, -5.7, 0.8), (15.0, 0.3, 3.3), 'glass', 0.08)
        for k in range(6):
            y = -6.2 + 1.5 * k
            bx('siph_pad%d' % k, (-9.8, y - 0.3, 1.5), (-9.1, y + 0.3, 1.52), 'gold', 0.0)
            bx('cer_pad%d' % k, (-11.2, y - 0.3, 0.8), (-10.5, y + 0.3, 0.82), 'gold', 0.0)
            bond('bond_b%d' % k, coll, M['gold'], (-9.45, y, 1.52), (-10.85, y, 0.82), h=0.8)
        # fibres inside the FAUs (8 each) and the two flat ribbons leaving +X, fading out
        for nm, (x0, x1, yc, zc) in (('t', (4.0, 14.0, 9.0, 1.25)), ('b', (5.0, 15.0, -2.7, 2.05))):
            for k in range(8):
                y = yc + (k - 3.5) * 0.36
                C.cyl('fib_%s%d' % (nm, k), 0.12, x1 - x0 - 0.3, ((x0 + x1) / 2 + 0.15, y, zc), 'X', M['fibre'], coll, verts=10)
            pts = [Vector((x1 - 0.5, yc, zc)), Vector((x1 + 6, yc, zc + 0.2)), Vector((x1 + 16, yc + (2 if nm == 't' else -2), zc - 0.3)),
                   Vector((x1 + 36, yc + (5 if nm == 't' else -5), zc - 1.5))]
            rb = C.ribbon_bm(C.catmull(pts, 10), 3.0, normal=(0, 0, 1))
            ob = C._bm_object('ribbon_' + nm, rb, M['ribbon'], coll)
            for p_ in ob.data.polygons:
                p_.use_smooth = False          # flat ribbon, not a round hose
            sol = ob.modifiers.new('thick', 'SOLIDIFY')
            sol.thickness = 0.30
        # junction glows (FAU-chip interfaces): thin line along Y + small saturated halo, both fade by alpha
        self.glows = []
        for nm, (x, yc, z, ln) in (('t', (4.0, 9.0, 0.30, 4.6)), ('b', (5.0, -2.7, 1.15, 5.6))):
            ln_ob = C.cyl('jline_' + nm, 0.22, ln, (x + 0.05, yc, z), 'Y', self.m_line, coll, verts=12)
            C.emitter_only(ln_ob)
            bm = bmesh.new()
            bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
            g = C._bm_object('jglow_' + nm, bm, self.m_glow, coll)
            for p_ in g.data.polygons:
                p_.use_smooth = True
            # centred just outside the FAU end face at fibre height, so the fibres / ribbon inside the FAU do not
            # cover half of it (REVIEW2 item 7)
            g.location = (x - 0.45, yc, z + 0.9)
            g.scale = (2.6, ln / 2 + 1.3, 2.6)
            C.emitter_only(g)
            self.glows.append(g)
        # camera: fit PCB + ribbons 74 % -> 62 % of the width, target toward the joints at the start
        self.cam = C.new_camera('Cam_module', coll, 50)
        self.cam.data.clip_start = 1.0
        sc = bpy.context.scene
        pts = [Vector((x, y, z)) for x in (-32, 44) for y in (-15, 15) for z in (-1, 3.3)]
        t0, d0 = C.fit_view(sc, self.cam, pts, (0, 0, 0), -15, 60, 50, 0.13)
        t1, d1 = C.fit_view(sc, self.cam, pts, (0, 0, 0), -10, 70, 50, 0.19)
        t0 = Vector(t0).lerp(Vector((6.0, 3.0, 1.0)), 0.25)
        self.K = [(158, (tuple(t0), -15.0, 60.0, d0, 50.0)), (180, (t1, -10.0, 70.0, d1, 50.0))]
        C.studio_rig(coll, (0, 0, 0), 38.0, k=0.40, prefix='MOD_', rot_z=-12.0, rim_k=0.5, back_k=0.35)

    def apply(self, f):
        lv = 1.0 - C.ramp(f, 166, 172)
        C.set_ctrl(self.m_glow, 'CTRL_level', 1.0 * lv)
        C.set_ctrl(self.m_line, 'CTRL_level', lv)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return ModuleShot(coll)
