"""Shot 'rdl' (S7, frames 138-166, key 160), 1 u = 10 cm.

Review 3 #2 (supersedes the DIRECTOR.md S7 "Supports" and "Camera" items): two moulded panels side by
side float (no pins; soft contact shadows on a catcher 0.7 below) and are always seen from above. Left
(x -2.0) gets the grey-silver balance film on the BACK of its glass carrier (TWM635119U fig 4A), shown as
a vacuum lamination: 138-142 both panels hover 0.7 above their rest height over a warm-grey satin sheet
(the S1 balance-film look) whose -X end is curled up (it relaxes flat 142-145); 142.5-146.5 both panels
are set down, the left one onto the sheet (a 0.10 lip stays), the right one to the same height onto
nothing (the control); 146-147.5 a pale glint runs along the film's front lip. Three process cycles
(149, 152, 155; 3 frames each) on both panels: seed silver, an opaque yellow cue bar sweeping along X
with the copper pattern of the new RDL layer appearing behind it; the control panel's dome steps up to
1/3, 2/3, 3/3 of 0.45, the left panel stays flat. A low glossy-only strip light behind the panels puts a
highlight in the flat left copper. Warp greatly exaggerated; 3 layers shown (narrative choice).
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

CX = (-2.0, 2.0)
GS = 3.4
MS = 2.9
Z_GLASS = (0.0, 0.07)
Z_TB = (0.07, 0.085)
Z_MOULD = (0.085, 0.205)
Z_RDL = [(0.2058 + 0.01 * k, 0.2142 + 0.01 * k) for k in range(3)]   # small gaps: no coplanar faces
TOPZ = Z_RDL[-1][1]
AMP = 0.45
CYCLES = (149.0, 152.0, 155.0)
BAL_T = 0.13                      # balance film thickness (exaggerated, >= 5 px lip band at 390 px)
BAL_OV = 0.10                     # review 3 #2: 0.10 lip around the glass
BAL_W = GS + 2 * BAL_OV
N = 30
# review 3 #2: lamination by set-down
HOVER = 0.7
DESC = (142.5, 146.5)             # both panels descend (trapezoid)
CURL = (142.0, 145.0)             # the sheet's curled -X end relaxes flat
CURL_L, CURL_PHI = 0.8, math.radians(90.0)
GLINT = (146.0, 147.5)            # "laminated" beat: a pale glint along the front lip
Z_FLOOR = -0.65                   # catcher ~0.5 below the film (0.7 below the glass): a tighter soft shadow


def hover(f):
    return HOVER * (1.0 - C.trap(f, *DESC, acc=0.3))


def curl_phi(f):
    return CURL_PHI * (1.0 - C.ramp(f, *CURL))


def cam_az(f):
    """review 3 #2b: az 24 -> 30 drift (30 at the key), 30.5 at the end of the shot."""
    return 24.0 + 6.0 * C.lin(f, 138.0, 160.0) + 0.5 * C.lin(f, 160.0, 166.0)


EL_KEYS = [(138.0, 28.0), (143.6, 28.0), (147.0, 26.5), (150.0, 21.5)]   # always above, |d el| <= 4 / frame; key el 21.5 (20 +- 2)


def cam_el(f):
    return C.keyed(f, EL_KEYS)


def dome_amp(f):
    a = 0.0
    for c in CYCLES:
        a += AMP / 3 * C.ramp(f, c + 2.2, c + 3.0)
    return a


def cam_keys(sc, cam):
    """Camera keys [(f, (target, dist))] solved on `cam` (review 4 #6: stages/s8_debond.py solves the same keys
    so its opening camera lands its panel on the left S7 panel at 162-164)."""
    x0, x1 = CX[0] - BAL_W / 2, CX[1] + GS / 2

    def box(z0, z1, xa=x0, xb=x1):
        return C.box_pts((xa + xb) / 2, 0, (z0 + z1) / 2, xb - xa, BAL_W, z1 - z0)
    hov = box(-BAL_T, TOPZ + HOVER)
    rest = box(-BAL_T, TOPZ + 0.05)
    key = box(-BAL_T, TOPZ + 0.05) + [Vector((CX[1], 0, TOPZ + AMP + 0.05))]
    tA, dA = C.fit_frac(sc, cam, hov, (0, 0, 0.4), cam_az(138), cam_el(138), 50.0, fw=WIDE_FW, fh=0.74)
    tB, dB = C.fit_frac(sc, cam, hov, (0, 0, 0.4), cam_az(143.6), cam_el(143.6), 50.0, fw=WIDE_FW, fh=0.74)
    tB2, dB2 = C.fit_frac(sc, cam, rest, (0, 0, 0.1), cam_az(147.0), cam_el(147.0), 50.0, fw=WIDE_FW, fh=0.74)
    tC, dC = C.fit_frac(sc, cam, rest, (0, 0, 0.1), cam_az(150.0), cam_el(150.0), 50.0, fw=WIDE_FW, fh=0.74)
    tK, dK = C.fit_frac(sc, cam, key, (0, 0, 0.2), cam_az(160.0), cam_el(160.0), 50.0, fw=WIDE_FW, fh=0.74)
    return [(138.0, (tA, dA)), (143.6, (tB, dB)), (147.0, (tB2, dB2)), (150.0, (tC, dC)),
            (160.0, (tK, dK)), (166.0, (tK, dK * 0.99))]


def cam_pose(K, f):
    """(target, az, el, dist, lens) at frame f."""
    if f <= K[0][0]:
        tg, d = K[0][1]
    elif f >= K[-1][0]:
        tg, d = K[-1][1]
    else:
        for (fa, (ta, da)), (fb, (tb, db)) in zip(K, K[1:]):
            if fa <= f <= fb:
                t = C.ramp(f, fa, fb)
                tg = C.lerpv(ta, tb, t)
                d = math.exp(C.lerp(math.log(da), math.log(db), t))
                break
    return tg, cam_az(f), cam_el(f), d, 50.0


BAR0, BAR1 = 0.5, 2.3               # review 1 #11: one combined cue per cycle, sweeping c+0.5 .. c+2.3


def bar_x(f, c):
    """World x of the cue bar during cycle c, else None (leading edge at +X)."""
    if c + BAR0 - 0.15 <= f <= c + BAR1 + 0.15:
        return C.lerp(-4.0, 4.0, C.lin(f, c + BAR0, c + BAR1))
    return None


def film_path(phi):
    """Centre line of the balance-film sheet (XZ plane, +X direction): the -X end curled up by phi over the
    last CURL_L (circular arc), the rest flat at the film's mid-thickness."""
    x0, x1 = CX[0] - BAL_W / 2, CX[0] + BAL_W / 2
    zc = -BAL_T / 2
    xc = x0 + CURL_L
    pts = []
    if phi > 1e-4:
        rho = CURL_L / phi
        n = 12
        for i in range(n, 0, -1):
            a = phi * i / n
            pts.append(Vector((xc - rho * math.sin(a), 0.0, zc + rho * (1 - math.cos(a)))))
    else:
        pts.append(Vector((x0, 0.0, zc)))
    pts.append(Vector((xc, 0.0, zc)))
    pts.append(Vector((x1, 0.0, zc)))
    return pts


def mat_rdl(name, kind):
    """RDL layer: pale seed silver (CTRL_seed, uniform) -> copper pattern behind the litho front
    (CTRL_front, panel-local x); outside the lines the layer is transparent. CTRL_etch / CTRL_etchon:
    faint cyan sheen band."""
    mat = bpy.data.materials.new(name)
    nt, N_, L = C._nodes(mat)
    out = N_.new('ShaderNodeOutputMaterial')
    p = N_.new('ShaderNodeBsdfPrincipled')
    sep = C.separate(nt, C.position(nt, 'OBJECT'))
    x, y = sep['X'], sep['Y']

    def stripes(c, pitch, w):
        fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', c, pitch))
        d = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), pitch)
        return C.maprange(nt, d, w / 2 + 0.004, w / 2 - 0.004, interp='LINEAR')

    def block(c, size=0.5, pitch=0.58):
        fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'ADD', C.mnode(nt, 'DIVIDE', c, pitch), 0.5))
        d = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), pitch)
        return C.maprange(nt, d, size / 2, size / 2 - 0.01, interp='LINEAR')
    inner = C.mnode(nt, 'MULTIPLY', C.maprange(nt, C.mnode(nt, 'ABSOLUTE', x), 1.42, 1.4, interp='LINEAR'),
                    C.maprange(nt, C.mnode(nt, 'ABSOLUTE', y), 1.42, 1.4, interp='LINEAR'))
    if kind == 1:
        pat = C.mask_mul(nt, stripes(y, 0.08, 0.034), block(x), block(y))
    elif kind == 2:
        pat = C.mnode(nt, 'MULTIPLY', stripes(x, 0.08, 0.03), inner)
    else:
        # fan-out traces from each die block centre to a pad grid
        bx = C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'FRACT', C.mnode(nt, 'ADD', C.mnode(nt, 'DIVIDE', x, 0.58), 0.5)), 0.58), 0.29)
        by = C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'FRACT', C.mnode(nt, 'ADD', C.mnode(nt, 'DIVIDE', y, 0.58), 0.5)), 0.58), 0.29)
        th = C.mnode(nt, 'ARCTAN2', by, bx)
        rr = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', bx, bx), C.mnode(nt, 'MULTIPLY', by, by)))
        sp = C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SINE', C.mnode(nt, 'MULTIPLY', th, 6.0)))
        spoke = C.maprange(nt, C.mnode(nt, 'MULTIPLY', sp, rr), 0.022, 0.012, interp='LINEAR')
        spoke = C.mnode(nt, 'MULTIPLY', spoke, C.maprange(nt, rr, 0.06, 0.08, interp='LINEAR'))
        spoke = C.mnode(nt, 'MULTIPLY', spoke, C.maprange(nt, rr, 0.25, 0.23, interp='LINEAR'))
        pads = C.mnode(nt, 'MULTIPLY', stripes(bx, 0.29, 0.07), stripes(by, 0.29, 0.07))
        ring = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', rr, 0.27)), 0.03, 0.02, interp='LINEAR')
        pat = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MAXIMUM', spoke, C.mnode(nt, 'MULTIPLY', pads, ring)), inner)
        pat = C.mnode(nt, 'MAXIMUM', pat, C.mnode(nt, 'MULTIPLY', C.maprange(nt, rr, 0.06, 0.05, interp='LINEAR'), inner))
    behind = C.maprange(nt, C.mnode(nt, 'SUBTRACT', C.ctrl(nt, 'CTRL_front', -9.0), x), -0.03, 0.03, interp='LINEAR')
    seed = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MULTIPLY', C.ctrl(nt, 'CTRL_seed', 0.0), 0.8), C.mnode(nt, 'SUBTRACT', 1.0, behind))
    seed = C.mnode(nt, 'MULTIPLY', seed, inner)
    cu = C.mnode(nt, 'MULTIPLY', pat, behind)
    mx = N_.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    L.new(cu, mx.inputs['Factor'])
    mx.inputs['A'].default_value = (*C.hexlin('#aeb3b8'), 1)
    mx.inputs['B'].default_value = (*C.hexlin(C.PAL['copper']), 1)
    L.new(mx.outputs['Result'], p.inputs['Base Color'])
    p.inputs['Metallic'].default_value = 1.0
    L.new(C.mnode(nt, 'ADD', 0.32, C.mnode(nt, 'MULTIPLY', cu, -0.07)), p.inputs['Roughness'])
    band = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', x, C.ctrl(nt, 'CTRL_etch', -9.0))), 0.35, 0.0, interp='SMOOTHSTEP')
    p.inputs['Emission Color'].default_value = (*C.hexlin(C.PAL['cool']), 1)
    L.new(C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MULTIPLY', band, C.ctrl(nt, 'CTRL_etchon', 0.0)), C.mnode(nt, 'ADD', cu, 0.0)), p.inputs['Emission Strength'])
    alpha = C.mnode(nt, 'MAXIMUM', cu, seed)
    tr = N_.new('ShaderNodeBsdfTransparent')
    sh = N_.new('ShaderNodeMixShader')
    L.new(alpha, sh.inputs['Fac'])
    L.new(tr.outputs[0], sh.inputs[1])
    L.new(p.outputs[0], sh.inputs[2])
    L.new(sh.outputs[0], out.inputs['Surface'])
    return mat


COPPER_W = 700.0                 # glossy-only strip light power (flat left copper highlight)
WIDE_FW = 0.80


class RdlShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        self.m_glass = C.mat_glass_illus('S7 glass')
        self.m_tb = C.pbr('S7 TBDB', C.PAL['tbdb'], rough=0.12, coat=0.8, coat_rough=0.03)
        self.m_mould = C.pbr('S7 mould', C.PAL['mould'], rough=0.65, bump=0.15, bump_scale=220.0, bump_dist=0.002)
        # balance film: the S1 balance-film satin (C.mat_balance) with the warm-grey edge band (#8f8a7e,
        # darker and warmer than the cyan glass edge) and a faint cyan rim; review 3 #2c: a pale glint runs
        # along the front lip (emission ~0.3) as the "laminated" beat
        self.m_bal = C.balance_edge(C.mat_balance('S7 balance film'), band='#8f8a7e', rim=0.06)
        nt = self.m_bal.node_tree
        out = [n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'][0]
        src = out.inputs['Surface'].links[0].from_socket
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        band = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', sep['X'], C.ctrl(nt, 'CTRL_gx', -9.0))), 0.55, 0.0, interp='SMOOTHSTEP')
        front = C.maprange(nt, sep['Y'], -(GS / 2 - 0.02), -(GS / 2 + 0.02), interp='LINEAR')
        em = nt.nodes.new('ShaderNodeEmission')
        em.inputs['Color'].default_value = (1.0, 0.97, 0.92, 1)
        nt.links.new(C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MULTIPLY', band, front), C.ctrl(nt, 'CTRL_glint', 0.0)), em.inputs['Strength'])
        ad = nt.nodes.new('ShaderNodeAddShader')
        nt.links.new(src, ad.inputs[0])
        nt.links.new(em.outputs[0], ad.inputs[1])
        nt.links.new(ad.outputs[0], out.inputs['Surface'])
        self.m_rdl = [[mat_rdl('S7 rdl%d p%d' % (k + 1, i), k + 1) for k in range(3)] for i in range(2)]
        self.panels = []
        for i, cx in enumerate(CX):
            P = {}
            P['glass'] = C.empty_mesh_object('S7 glass%d' % i, coll, self.m_glass)
            P['tb'] = C.empty_mesh_object('S7 tbdb%d' % i, coll, self.m_tb)
            P['mould'] = C.empty_mesh_object('S7 mould%d' % i, coll, self.m_mould)
            P['rdl'] = [C.empty_mesh_object('S7 rdl%d_%d' % (k, i), coll, self.m_rdl[i][k]) for k in range(3)]
            for ob in [P['glass'], P['tb'], P['mould']] + P['rdl']:
                ob.location = (cx, 0, 0)
            self.panels.append(P)
        self.bal = C.empty_mesh_object('S7 balance film', coll, self.m_bal)
        # process cue bars (opaque yellow, violet leading edge)
        self.m_bar = C.pbr('S7 cue bar', '#e8c23a', rough=0.4, emit=C.PAL['litho'], emit_strength=4.0)
        bt = self.m_bar.node_tree
        uvn = bt.nodes.new('ShaderNodeUVMap')
        lead = C.mnode(bt, 'GREATER_THAN', C.separate(bt, uvn.outputs[0])['Y'], 0.7)
        pb = C.principled(bt)
        for sock, a, b in (('Base Color', C.hexlin('#e8c23a'), C.hexlin('#8a6cff')), ('Emission Color', C.hexlin(C.PAL['litho']), C.hexlin(C.PAL['uv']))):
            mx = bt.nodes.new('ShaderNodeMix')
            mx.data_type = 'RGBA'
            bt.links.new(lead, mx.inputs['Factor'])
            mx.inputs['A'].default_value = (*a, 1)
            mx.inputs['B'].default_value = (*b, 1)
            bt.links.new(mx.outputs['Result'], pb.inputs[sock])
        self.bars = [C.empty_mesh_object('S7 bar%d' % i, coll, self.m_bar) for i in range(2)]
        for b in self.bars:
            C.no_shadow(b)
        # lights + soft contact shadows (review 3 #2a: the panels float like every other object)
        self.rig = C.studio_rig(coll, (0, 0, 0.1), 3.8, k=0.38, prefix='S7_')
        fl = C.shadow_floor(coll, Z_FLOOR, size=60, name='S7_floor')
        C.contact_shadow(coll, fl, (0, 0, 0), height=7.0, spot_w=2600.0, lift_w=9000.0, cone=74, soft=0.55)
        C.light_exclude(self.rig['violet'], [self.bal], 'S7_violet_excl')
        C.light_exclude(self.rig['cyan'], [self.bal], 'S7_cyan_excl')      # warm-grey satin, no cyan cast
        # review 3 #2d: a low, wide strip light behind the panels, seen only in glossy reflections of the
        # copper (light-linked to the RDL layers), so the flat left copper top reads copper at el 20 / az 30
        r = Vector((-math.sin(math.radians(30)) * math.cos(math.radians(20)), math.cos(math.radians(30)) * math.cos(math.radians(20)), math.sin(math.radians(20))))
        self.cu_light = C.area_light('S7 copper strip', coll, tuple(Vector((-1.0, 0, 0.2)) + r * 11.0), (-1.0, 0, 0.2), 18.0, 3.0,
                                     COPPER_W, (1.0, 0.96, 0.9), spread=90, glossy=True, diffuse=False)
        C.light_include(self.cu_light, [ob for P in self.panels for ob in P['rdl']], 'S7_copper_incl')
        # camera: always above (review 3 #2b), both panels at 78-80 % of the width from the first frame (a tighter
        # start put the right panel across the frame edge); review 3 #2f: the S6 end camera drifts so its panel
        # lands on the left S7 panel at the 140 dissolve (stages/s6_carrier.py, S7_LEFT)
        self.cam = C.new_camera('S7_Cam', coll, 50)
        self.K = cam_keys(sc, self.cam)

    def camera(self, f):
        C.place_camera(self.cam, *cam_pose(self.K, f))

    def reg_points(self, f):
        """qa REG (review 4 #6 / #9): the left panel's top face (the S8 panel lands on it at 162-164)."""
        z = TOPZ + hover(f)
        return [Vector((CX[0] + x, y, z)) for x in (-GS / 2, 0.0, GS / 2) for y in (-GS / 2, 0.0, GS / 2)]

    def panel_geo(self, i, amp):
        hx = hy = GS / 2
        zf = (lambda x, y: C.dome_z(x, y, amp, hx, hy)) if amp > 1e-5 else None
        P = self.panels[i]
        C.rebuild(P['glass'], C.grid_slab_bm(GS, GS, N, N, Z_GLASS[0], Z_GLASS[1], zf), smooth=True)
        C.rebuild(P['tb'], C.grid_slab_bm(GS, GS, N, N, Z_TB[0], Z_TB[1], zf), smooth=True)
        C.rebuild(P['mould'], C.grid_slab_bm(MS, MS, N, N, Z_MOULD[0], Z_MOULD[1], zf), smooth=True)
        for k in range(3):
            C.rebuild(P['rdl'][k], C.grid_slab_bm(MS, MS, N, N, Z_RDL[k][0], Z_RDL[k][1], zf), smooth=True)

    def apply(self, f):
        amp = dome_amp(f)
        hz = hover(f)
        self.panel_geo(0, 0.0)
        self.panel_geo(1, amp)
        for i, cx in enumerate(CX):
            P = self.panels[i]
            for ob in [P['glass'], P['tb'], P['mould']] + P['rdl']:
                ob.location = (cx, 0, hz)
        # the balance-film sheet: curled -X end relaxing flat 142-145 (the panel above is still >= 0.2 clear)
        bm, _ = C.ribbon_bm(film_path(curl_phi(f)), (0, 1, 0), BAL_W, BAL_T)
        C.rebuild(self.bal, bm, smooth=False)
        gx = C.lerp(CX[0] - BAL_W / 2 - 0.4, CX[0] + BAL_W / 2 + 0.4, C.lin(f, *GLINT))
        g_on = 0.35 if GLINT[0] - 0.2 <= f <= GLINT[1] + 0.2 else 0.0
        C.set_ctrls(self.m_bal, CTRL_gx=gx, CTRL_glint=g_on)
        # process cycles (review 1 #11): per cycle the new seed-silver layer appears (c-0.2..c+0.4), one
        # opaque cue bar (violet leading edge, yellow body, 0.12 wide) sweeps both panels c+0.5..c+2.3
        # and the copper pattern appears right behind it; the control panel's dome steps up after it
        bars = None
        for k, c in enumerate(CYCLES):
            seed = C.ramp(f, c - 0.2, c + 0.4)
            bx = bar_x(f, c)
            front_w = C.lerp(-4.0, 4.0, C.lin(f, c + BAR0, c + BAR1)) - 0.06 if f >= c + BAR0 else -9.0
            if bx is not None:
                bars = bx
            for i, cx in enumerate(CX):
                C.set_ctrls(self.m_rdl[i][k], CTRL_seed=seed, CTRL_front=front_w - cx, CTRL_etchon=0.0)
        # litho bars: thin opaque yellow ribbons riding just above each panel's top at the sweep x
        for i, (cx, b) in enumerate(zip(CX, self.bars)):
            if bars is None or abs(bars - cx) > GS / 2:
                b.hide_render = True
                continue
            b.hide_render = False
            lx = bars - cx
            a = amp if i == 1 else 0.0
            pts = [Vector((bars, -GS / 2 + GS * j / 24, hz + TOPZ + 0.04 + C.dome_z(lx, -GS / 2 + GS * j / 24, a, GS / 2, GS / 2))) for j in range(25)]
            bm, _ = C.ribbon_bm(pts, (1, 0, 0), 0.12, 0.02)
            C.rebuild(b, bm, smooth=False)
        self.cu_light.data.energy = COPPER_W
        self.camera(f)


def build(coll, **kw):
    return RdlShot(coll)
