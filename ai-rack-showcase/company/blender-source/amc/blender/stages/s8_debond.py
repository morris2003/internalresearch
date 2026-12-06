"""Shot 'debond' (S8, frames 162-186, key 173), 1 u = 10 cm.

The filmed (flat) panel from S7, flipped: glass on top, on a black vacuum chuck. The balance film on the
carrier back is peeled first (165.5-169, diagonally from the (+X, +Y) corner, the flap trailing low at
40 deg and taken up close behind the peel line). A slim brushed-aluminium gantry with a small white
laser head scans 8 rows serpentine (167.5-175.5, one row per frame, T0 = 167.5): an opaque violet beam core with a soft sleeve goes through the glass to the black release layer;
scanned rows turn hazy charcoal, with a violet afterglow decaying over 1.5 frames (all computed in the
shader from the frame number). The gantry retreats and fades; the glass carrier rises straight up to
1.1 (177-181), its underside clean, the hazy residue staying on the panel. Review 4 #6: the shot opens on the
S7 camera moved onto this panel (it lands on the left S7 panel at 162-164) and drifts to its framing 163-166.5.
Serpentine scan, transparent carrier, no mechanical force: Brewer Science US10968348B2 (industry).
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C
from stages import s7_rdl as S7

GS = 3.4
Z_MOULD = (0.03, 0.15)
Z_TB = (0.15, 0.165)
Z_GLASS = (0.165, 0.235)
Z_BAL = (0.2355, 0.2555)
ROWS = 8
RP = GS / ROWS
T0 = 167.5          # row r is scanned during [T0 + r, T0 + r + 1]; review 2 #5: every integer frame
                    # catches the head mid-row (x = 0), so it steps in Y only (no left-right strobe)
Z_GANTRY = 1.15
# review 4 #6: opening camera = the S7 camera shifted from the left S7 panel (x -2.0, top z 0.234) to this
# panel (x 0, top z 0.2555); it leaves that pose over OPEN (trapezoid) for the S8 framing. It starts at 163.0 (top-face
# centre still within 0.02 of the left S7 panel's at 164) and lands by 166.5, before the peel uncovers the black
# release layer (a later drift, 164-167.5 / 168.5, made dL 19-27 at 167-168 on the light page)
OPEN = (163.0, 166.5)
OPEN_DX = (-S7.CX[0], 0.0, Z_BAL[1] - S7.TOPZ)


def row_y(r):
    return GS / 2 - RP / 2 - RP * r


def beam_state(f):
    """(on, x, y, row)."""
    on = C.ramp(f, T0 - 0.3, T0) * (1 - C.ramp(f, T0 + ROWS, T0 + ROWS + 0.3))
    t = min(max(f - T0, 0.0), ROWS - 1e-4)
    r = int(t)
    u = t - r
    x = (-GS / 2 + GS * u) if r % 2 == 0 else (GS / 2 - GS * u)
    return on, x, row_y(r), r


class DebondShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        anod = C.mat_anod('S8 anod')
        # review 1 #17: the black chuck fades bottom-up during the debond -> ft dissolve (from 182)
        self.m_chuck = anod
        an = anod.node_tree
        cz = C.ctrl(an, 'CTRL_cz', -5.0)
        C.fade_holdout(anod, C.maprange(an, C.separate(an, C.position(an, 'WORLD'))['Z'], C.mnode(an, 'SUBTRACT', cz, 0.1), cz), ctrl_alpha=False)
        cer = C.pbr('S8 porous', '#8f8c86', rough=0.8, bump=0.25, bump_scale=160.0, bump_dist=0.003)
        C.box('S8 chuck', (3.0, 3.0, 0.35), (0, 0, -0.175 - 0.002), anod, coll, bevel=0.03)
        C.box('S8 chuck top', (2.8, 2.8, 0.004), (0, 0, -0.001), cer, coll)
        m_mould = C.pbr('S8 mould', C.PAL['mould'], rough=0.65, bump=0.15, bump_scale=220.0, bump_dist=0.002)
        m_cu = C.pbr('S8 rdl', C.PAL['copper'], rough=0.3, metal=1.0)
        C.box('S8 rdl', (2.9, 2.9, 0.03), (0, 0, 0.015), m_cu, coll)
        C.box('S8 mould', (2.9, 2.9, 0.12), (0, 0, 0.09), m_mould, coll)
        self.m_tb = self.mat_release()
        C.box('S8 release layer', (GS, GS, 0.015), (0, 0, (Z_TB[0] + Z_TB[1]) / 2), self.m_tb, coll)
        self.m_glass = C.mat_glass_illus('S8 glass', clear=0.975)
        self.glass = C.box('S8 glass', (GS, GS, 0.0695), (0, 0, 0), self.m_glass, coll, bevel=0.004)
        # review 2 #6: tapered glint strips on the carrier top (hidden under the balance film until it is
        # peeled), so the lifted carrier reads as a glass plate, not an empty outline
        gl = C.mesh_object('S8 glints', C.glint_bm(GS, GS, 0.0348 + 0.0012), coll, C.mat_glint('S8 glint', 0.35), smooth=False)
        gl.parent = self.glass
        # balance film (peel with take-up alpha)
        self.m_bal = C.balance_edge(C.mat_balance('S8 balance film'), band='#8a8c84', rim=0.2)
        # review 2 #11: seen from above under the full key the film read pale sage; a darker albedo gives
        # the same on-screen warm grey as in S1 / S7 (about #8a8c84)
        C.principled(self.m_bal.node_tree).inputs['Base Color'].default_value = (*C.hexlin('#55574f'), 1)
        C.attr_alpha(self.m_bal, 'peelu', 0.34, 0.342)     # hard take-up line close behind the peel line
        self.bal = C.empty_mesh_object('S8 balance film', coll, self.m_bal)
        # gantry (review 2 #5): a slim mid-grey brushed-aluminium beam (half the old cross-section, span =
        # glass + 0.3, ends fading over the last 0.25 = 7 % of the span; Transparent, not Holdout, so the
        # ends never cut the panel behind them), a small white laser head, black lens tube
        self.gantry = C.new_empty('S8 gantry', coll)
        self.m_gb = C.pbr('S8 gantry beam', '#a7adb4', rough=0.35, metal=0.7, aniso=0.5)
        fac = C.soft_mask(self.m_gb.node_tree, 'axis', 'WORLD', axis='X', d0=1.6, d1=1.85, absolute=True)
        C.fade_holdout(self.m_gb, fac, ctrl_alpha=True, transparent=True)
        self.m_gh = C.fade_holdout(C.mat_powder('S8 laser head'), None, ctrl_alpha=True)
        self.m_gl = C.fade_holdout(C.mat_anod('S8 lens'), None, ctrl_alpha=True)
        C.box('S8 gantry beam', (GS + 0.3, 0.15, 0.14), (0, 0.0, Z_GANTRY + 0.07), self.m_gb, coll, bevel=0.012).parent = self.gantry
        self.head = C.new_empty('S8 head', coll)
        self.head.parent = self.gantry
        C.box('S8 head', (0.28, 0.28, 0.4), (0, -0.2, Z_GANTRY - 0.2), self.m_gh, coll, bevel=0.02).parent = self.head
        C.cyl('S8 lens', 0.05, 0.15, (0, -0.2, Z_GANTRY - 0.4 - 0.075), self.m_gl, coll, seg=24).parent = self.head
        # beam (core + sleeve), spot disc, violet point light
        self.m_core, self.m_sleeve = C.mat_beam('S8 beam', C.PAL['uv'], core_strength=14.0, sleeve_strength=2.5)
        # review 1 #12: a violet core (#9b7bff), not white
        em = [n for n in self.m_core.node_tree.nodes if n.type == 'EMISSION'][0]
        em.inputs['Color'].default_value = (*C.hexlin('#9b7bff'), 1)
        self.core = C.cyl('S8 beam core', 0.006, 1.0, (0, 0, 0.5), self.m_core, coll, seg=12)
        self.core.data.transform(Matrix.Translation((0, 0, 0)))
        self.sleeve = C.cyl('S8 beam sleeve', 0.03, 1.0, (0, 0, 0.5), self.m_sleeve, coll, seg=24)
        for ob in (self.core, self.sleeve):
            ob.data.transform(Matrix.Translation((0, 0, 0.5)))
            C.glow_only(ob)
        self.m_spot = C.mat_emit('S8 spot', C.hexlin('#b9a3ff'), 6.0)
        self.spot = C.cyl('S8 spot', 0.035, 0.002, (0, 0, Z_TB[1] + 0.001), self.m_spot, coll, seg=24)
        C.glow_only(self.spot)
        ld = bpy.data.lights.new('S8 hit light', 'POINT')
        ld.color = C.hexlin(C.PAL['uv'])
        ld.shadow_soft_size = 0.05
        self.hit = bpy.data.objects.new('S8 hit light', ld)
        coll.objects.link(self.hit)
        # lights + contact shadow
        self.rig = C.studio_rig(coll, (0, 0, 0.2), 2.0, k=0.38, prefix='S8_')
        # the glossy black release layer must read black: the big soft key / top / fill are kept out of
        # glossy rays (they turned the unscanned rows grey); rims and back light still give glints
        for k in ('key', 'top', 'fill', 'back'):
            self.rig[k].visible_glossy = False
        self.hit.visible_glossy = False
        C.light_exclude(self.rig['violet'], [self.bal], 'S8_violet_excl')
        fl = C.shadow_floor(coll, -0.352, size=40, name='S8_floor')
        C.contact_shadow(coll, fl, (0, 0, 0), height=6.0, spot_w=1550.0, lift_w=7000.0, cone=64, soft=0.9)
        # camera
        self.cam = C.new_camera('S8_Cam', coll, 50)
        pts = C.box_pts(0, 0, 0.1, GS, GS, 0.25)
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, 0, 0.25), 20.0, 40.0, 50.0, fw=0.62, fh=0.8)
        tA = (tA[0], tA[1], tA[2] + 0.32)
        pts2 = C.box_pts(0, 0, 0.6, GS, GS, 1.4)
        tB, dB = C.fit_frac(sc, self.cam, pts2, (0, 0, 0.6), 28.0, 16.0, 50.0, fw=0.66, fh=0.75)
        self.K = [(162, (tA, 18.0, 40.0, dA * 1.02, 50.0)), (176, (tA, 20.0, 40.0, dA, 50.0)),
                  (180, (tB, 28.0, 16.0, dB, 50.0)), (186, (tB, 29.0, 16.0, dB * 0.99, 50.0))]
        # review 4 #6: the opening camera is the S7 camera (the same key solve, on this camera) moved by the
        # offset from the left S7 panel to this panel, so at 162-164 this panel lands on the left S7 panel (the
        # panel that goes on to the laser) instead of lying across both as a grey sheet; then it drifts to the
        # S8 framing (OPEN, done by 166.5, before the gantry arrives at 167.5)
        self.K7 = S7.cam_keys(sc, self.cam)

    def camera(self, f):
        st = C.cam_keys_apply(self.cam, f, self.K)
        if f >= OPEN[1]:
            return st
        tg, az, el, d, lens = S7.cam_pose(self.K7, f)
        o = ((tg[0] + OPEN_DX[0], tg[1] + OPEN_DX[1], tg[2] + OPEN_DX[2]), az, el, d, lens)
        u = C.trap(f, *OPEN, acc=0.3)
        return (C.lerpv(o[0], st[0], u), C.lerp(o[1], st[1], u), C.lerp(o[2], st[2], u),
                math.exp(C.lerp(math.log(o[3]), math.log(st[3]), u)), 50.0)

    def reg_points(self, f):
        """qa REG (review 4 #9): the panel's top face."""
        return [Vector((x, y, Z_BAL[1])) for x in (-GS / 2, 0.0, GS / 2) for y in (-GS / 2, 0.0, GS / 2)]

    def mat_release(self):
        """Glossy black release layer -> hazy charcoal where scanned; violet afterglow decaying over 1.5
        frames. Scan time per point computed from x, y (CTRL_f = frame)."""
        # review 1 #12: unscanned reads glossy black (<= #1a1c20: low specular, a thin coat), scanned is hazy
        # charcoal #41444c with fine grain; the violet afterglow lasts one row
        mat = C.pbr('S8 release', C.PAL['tbdb'], rough=0.12, coat=0.5, coat_rough=0.03, spec=0.25)
        nt = mat.node_tree
        N, L = nt.nodes, nt.links
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        x, y = sep['X'], sep['Y']
        r = C.mnode(nt, 'FLOOR', C.mnode(nt, 'DIVIDE', C.mnode(nt, 'SUBTRACT', GS / 2, y), RP))
        r = C.mnode(nt, 'MINIMUM', C.mnode(nt, 'MAXIMUM', r, 0.0), ROWS - 1)
        odd = C.mnode(nt, 'MODULO', r, 2.0)
        ue = C.mnode(nt, 'DIVIDE', C.mnode(nt, 'ADD', x, GS / 2), GS)
        uo = C.mnode(nt, 'SUBTRACT', 1.0, ue)
        u = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', ue, C.mnode(nt, 'SUBTRACT', 1.0, odd)), C.mnode(nt, 'MULTIPLY', uo, odd))
        u = C.mnode(nt, 'MINIMUM', C.mnode(nt, 'MAXIMUM', u, 0.0), 1.0)
        ts = C.mnode(nt, 'ADD', C.mnode(nt, 'ADD', T0, r), u)
        dt = C.mnode(nt, 'SUBTRACT', C.ctrl(nt, 'CTRL_f', 0.0), ts)
        haze = C.maprange(nt, dt, 0.0, 0.06, interp='SMOOTHSTEP')
        glow = C.mnode(nt, 'MULTIPLY', haze, C.maprange(nt, dt, 0.9, 0.0, interp='LINEAR'))
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 260.0
        nz.inputs['Detail'].default_value = 3.0
        L.new(C.position(nt, 'OBJECT'), nz.inputs['Vector'])
        hz_col = N.new('ShaderNodeMix')
        hz_col.data_type = 'RGBA'
        L.new(C.maprange(nt, nz.outputs['Fac'], 0.3, 0.7, 0.0, 1.0, interp='LINEAR'), hz_col.inputs['Factor'])
        hz_col.inputs['A'].default_value = (*C.hexlin('#373a41'), 1)
        hz_col.inputs['B'].default_value = (*C.hexlin('#4c4f57'), 1)
        mx = N.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        L.new(haze, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin(C.PAL['tbdb']), 1)
        L.new(hz_col.outputs['Result'], mx.inputs['B'])
        L.new(mx.outputs['Result'], p.inputs['Base Color'])
        L.new(C.mnode(nt, 'ADD', 0.12, C.mnode(nt, 'MULTIPLY', haze, 0.53)), p.inputs['Roughness'])
        L.new(C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', 1.0, haze), 0.5), p.inputs['Coat Weight'])
        p.inputs['Emission Color'].default_value = (*C.hexlin(C.PAL['uv']), 1)
        L.new(C.mnode(nt, 'MULTIPLY', glow, 1.6), p.inputs['Emission Strength'])
        return mat

    def bal_bm(self, prog):
        bm = bmesh.new()
        lay = bm.verts.layers.float.new('peelu')
        n = 44
        V = {}
        o = (GS / 2, GS / 2, 0)
        d = (-1, -1, 0)
        for i in range(n + 1):
            for j in range(n + 1):
                for k, z in enumerate(Z_BAL):
                    p = Vector((-GS / 2 + GS * i / n, -GS / 2 + GS * j / n, z))
                    q = C.peel_point(p, o, d, prog, 0.12, math.radians(40))     # review 2 #11: trails low
                    v = bm.verts.new(q)
                    v[lay] = C.peel_u(p, o, d, prog)
                    V[i, j, k] = v
        for i in range(n):
            for j in range(n):
                bm.faces.new((V[i, j, 1], V[i + 1, j, 1], V[i + 1, j + 1, 1], V[i, j + 1, 1]))
                bm.faces.new((V[i, j + 1, 0], V[i + 1, j + 1, 0], V[i + 1, j, 0], V[i, j, 0]))
        for i in range(n):
            for (a, b) in (((i, 0), (i + 1, 0)), ((n, i), (n, i + 1)), ((i + 1, n), (i, n)), ((0, i + 1), (0, i))):
                bm.faces.new((V[a[0], a[1], 0], V[b[0], b[1], 0], V[b[0], b[1], 1], V[a[0], a[1], 1]))
        return bm

    def apply(self, f):
        C.set_ctrl(self.m_tb, 'CTRL_f', f)
        # balance film peel 165.5-169 (review 2 #11: starts after the 162-166 dissolve; diagonal, taken up
        # close behind the peel line); the uncovered area grows evenly (a diagonal sweep uncovers a square
        # fastest mid-way)
        a = C.smoothstep(C.lin(f, 165.5, 169.0))
        g = math.sqrt(a / 2) if a <= 0.5 else 1 - math.sqrt((1 - a) / 2)
        prog = GS * math.sqrt(2) * g + 0.7 * a
        if f < 169.0:
            C.rebuild(self.bal, self.bal_bm(prog), smooth=True)
            self.bal.hide_render = False
        else:
            self.bal.hide_render = True
        # gantry (review 1 #5): fades in parked at row 0 (165.6-167.2), scans, fades out where it stands
        # at the last row (176.0-177.4); it never travels toward the frame top
        on, bx, by, r = beam_state(f)
        gy = by
        if f < T0:
            gy = row_y(0)
            bx = -GS / 2
        ga = C.smoothstep(C.lin(f, 165.0, 167.6)) * (1 - C.ramp(f, 176.0, 177.4))
        self.gantry.location = (0, gy + 0.2, 0)
        self.head.location = (bx, 0, 0)
        for m in (self.m_gb, self.m_gh, self.m_gl):
            C.set_ctrl(m, 'CTRL_alpha', ga)
        hid = ga <= 0.001
        for ob in [self.gantry] + list(self.gantry.children_recursive):
            ob.hide_render = hid
        # beam
        z0, z1 = Z_TB[1], Z_GANTRY - 0.55
        for ob in (self.core, self.sleeve):
            ob.location = (bx, gy, z0)
            ob.scale = (1, 1, z1 - z0)
            ob.hide_render = on <= 0.001
        for m in (self.m_core, self.m_sleeve):
            C.set_ctrl(m, 'CTRL_alpha', on)
        self.spot.location = (bx, gy, z0 + 0.001)
        self.spot.hide_render = on <= 0.001
        C.set_ctrl(self.m_spot, 'CTRL_emit', 6.0 * on)
        self.hit.location = (bx, gy, z0 + 0.12)
        self.hit.data.energy = 25.0 * on
        # glass carrier lifts straight up 177-181
        lift = 1.1 * C.ramp(f, 177, 181)
        C.set_ctrl(self.m_chuck, 'CTRL_cz', C.lerp(-0.6, -0.02, C.smootherstep(C.lin(f, 181.5, 185.5))))
        self.glass.location = (0, 0, (Z_GLASS[0] + Z_GLASS[1]) / 2 + 0.0002 + lift)
        C.place_camera(self.cam, *self.camera(f))


def build(coll, **kw):
    return DebondShot(coll)
