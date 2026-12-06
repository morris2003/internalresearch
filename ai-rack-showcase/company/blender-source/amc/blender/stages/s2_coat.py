"""Shot 'coat' (S2, frames 16-44, key 33): the roll-to-roll coating line (1 u = 1 m).

Left to right along +X: unwind (clear PET) -> comma coater (amber resin pool, glossy amber band) ->
curing tunnel (front slot window glows violet = UV in the first half, warm = oven in the second; slit
lights spill onto the web) -> laminating nip (milky liner from a small roll above) -> inspection bar
(cyan-white line sweeps 34-39) -> slitter (4 blades, 5 strips, gaps widen) -> 5 white rewind rolls.
The web state is a function of world X (steady-state process); a scroll texture moves at 0.12 u/frame.
16-26 a side close-up dollies from the coater to the tunnel entrance; a moving X window (CTRL_xc,
CTRL_hw, HOLDOUT) keeps the line ends off the frame edges, and opens fully by 31.
Look and coater type are art choices (DIRECTOR.md S2 tag).
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

V = 0.12                 # web speed, u / frame
WEB_Z = 1.10
WEB_W = 1.30
X_UNW, X_COAT, X_T0, X_T1, X_LAM, X_INSP, X_SLIT, X_RW = 0.4, 1.8, 2.6, 6.0, 6.6, 7.15, 7.8, 8.8
Z_UNW, Z_RW = 1.02, 0.92
STRIP_W = (WEB_W - 4 * 0.01) / 5
F0, F1 = 16, 44


def r_unw(f):
    return C.lerp(0.45, 0.42, C.lin(f, F0, F1))


def r_rw(f):
    return C.lerp(0.09, 0.20, C.lin(f, F0, F1))


def gap(x):
    return C.lerp(0.01, 0.04, C.smoothstep((x - X_SLIT) / 0.75))


def strip_y(i, x):
    return (i - 2) * (STRIP_W + gap(x))


def win(f, st):
    """(xc, hw): centre and half-width (alpha 1) of the X window, tied to the camera state so the
    faded ends stay inside the frame while the camera pulls back; fully open (whole line) by 32.5."""
    tgt, az, el, dist, lens = st
    w = dist * 36.0 / lens
    hw_cam = 0.5 * w * 0.58 / max(math.cos(math.radians(az)), 0.55) - 0.3
    hw = C.lerp(hw_cam, 7.0, C.ramp(f, 30.5, 32.5))
    return tgt[0], hw


class CoatShot(C.Shot):
    exposure = -0.8

    def __init__(self, coll):
        super().__init__(coll)
        self.coll = coll
        sc = bpy.context.scene
        M = self.M = {}
        M['powder'] = C.mat_powder('S2 powder')
        M['anod'] = C.mat_anod('S2 anod')
        M['steel'] = C.mat_ss('S2 steel')
        M['polish'] = C.mat_steel('S2 polished', tint=C.hexlin('#d4d8dc'), rough=0.24, aniso=0.7)
        M['rubber'] = C.mat_rubber('S2 rubber')
        M['pet'] = C.pbr('S2 PET roll', '#cfdde1', rough=0.25, coat=0.5)       # review 2 #14: opaque (no speckle)
        M['white'] = C.pbr('S2 white roll', '#e4e5e2', rough=0.48, sheen=0.15)
        M['liner'] = C.pbr('S2 liner', '#e9eef0', rough=0.35, coat=0.3, sheen=0.2)   # review 2 #14: opaque milky satin roll
        M['resin'] = C.pbr('S2 resin', C.PAL['amber'], rough=0.04, transmission=0.35, coat=1.0, coat_rough=0.02)
        M['web'] = self.mat_web()
        M['window'] = self.mat_window()
        objs = self.objs = []

        def add(ob):
            objs.append(ob)
            return ob
        P = M['powder']

        def side(name, x, w, h, sy, y=0.80, z0=0.55):
            """Back side (+Y): a solid white plate. Front side (-Y): an open frame (two posts and a
            top rail) so the rolls stay visible from the camera side."""
            if sy > 0:
                add(C.box(name, (w, 0.06, h), (x, sy * y, z0 + h / 2), P, coll, bevel=0.01))
            else:
                for dx in (-w / 2 + 0.04, w / 2 - 0.04):
                    add(C.box(name + ' post', (0.08, 0.06, h), (x + dx, sy * y, z0 + h / 2), P, coll, bevel=0.008))
                add(C.box(name + ' rail', (w, 0.06, 0.08), (x, sy * y, z0 + h - 0.04), P, coll, bevel=0.008))
        # ---------------- base cabinets with black kick plates
        units = [(0.0, 0.85, 1.5), (1.35, 2.25, 1.5), (2.6, 6.0, 1.7), (6.3, 6.95, 1.5), (7.0, 8.15, 1.5), (8.4, 9.25, 1.5)]
        for (x0, x1, d) in units:
            add(C.box('S2 cab', (x1 - x0, d, 0.48), ((x0 + x1) / 2, 0, 0.07 + 0.24), P, coll, bevel=0.012))
            add(C.box('S2 kick', (x1 - x0 - 0.06, d - 0.06, 0.07), ((x0 + x1) / 2, 0, 0.035), M['anod'], coll))
        # ---------------- unwind
        for sy in (-1, 1):
            side('S2 unw plate', X_UNW, 0.9, 1.0, sy)
            add(C.box('S2 unw bearing', (0.16, 0.08, 0.16), (X_UNW, sy * 0.85, Z_UNW), M['anod'], coll, bevel=0.01))
        self.unw = add(C.tube_mesh('S2 unwind', 0.45, 0.085, WEB_W + 0.02, coll, M['pet'], seg=96, axis='Y'))
        self.unw.location = (X_UNW, 0, Z_UNW)
        add(C.cyl('S2 unw core', 0.085, 1.66, (X_UNW, 0, Z_UNW), M['steel'], coll, axis='Y', seg=32))
        self.idler = add(C.cyl('S2 idler', 0.05, 1.5, (1.15, 0, 1.30), M['steel'], coll, axis='Y', seg=32))
        for sy in (-1, 1):
            add(C.box('S2 idler arm', (0.08, 0.04, 0.8), (1.15, sy * 0.78, 0.55 + 0.38), P, coll, bevel=0.008))
        # ---------------- comma coater
        self.back = add(C.cyl('S2 backing roll', 0.18, 1.5, (X_COAT, 0, WEB_Z - 0.18), M['polish'], coll, axis='Y', seg=64))
        self.comma = add(C.cyl('S2 comma roll', 0.12, 1.5, (X_COAT, 0, WEB_Z + 0.018 + 0.12), M['polish'], coll, axis='Y', seg=64))
        for sy in (-1, 1):
            side('S2 coat plate', X_COAT - 0.05, 0.8, 1.02, sy)
            add(C.box('S2 dam side', (0.22, 0.02, 0.16), (X_COAT - 0.15, sy * 0.66, WEB_Z + 0.08), M['steel'], coll))
        add(C.box('S2 dam back', (0.02, 1.34, 0.18), (X_COAT - 0.27, 0, WEB_Z + 0.09), M['steel'], coll))
        pool = C.box('S2 resin pool', (0.2, 1.3, 0.13), (X_COAT - 0.155, 0, WEB_Z + 0.065), M['resin'], coll, bevel=0.035, segs=4)
        add(pool)
        # ---------------- curing tunnel (white box, front slot window, slits at both ends)
        T0, T1, D, ZB, H = X_T0, X_T1, 1.7, 0.85, 0.6
        L = T1 - T0
        xm = (T0 + T1) / 2
        zs0, zs1 = 1.11, 1.29                      # slot window (review 1 #10: 0.18 high)
        add(C.box('S2 tun top', (L, D, 0.05), (xm, 0, ZB + H - 0.025), P, coll, bevel=0.012))
        add(C.box('S2 tun bottom', (L, D, 0.05), (xm, 0, ZB + 0.025), P, coll, bevel=0.012))
        add(C.box('S2 tun back', (L, 0.05, H), (xm, D / 2 - 0.025, ZB + H / 2), P, coll, bevel=0.008))
        add(C.box('S2 tun front lo', (L, 0.05, zs0 - ZB), (xm, -D / 2 + 0.025, (ZB + zs0) / 2), P, coll, bevel=0.008))
        add(C.box('S2 tun front hi', (L, 0.05, ZB + H - zs1), (xm, -D / 2 + 0.025, (zs1 + ZB + H) / 2), P, coll, bevel=0.008))
        add(C.box('S2 slot window', (L - 0.04, 0.012, zs1 - zs0), (xm, -D / 2 + 0.03, (zs0 + zs1) / 2), M['window'], coll))
        for xe in (T0, T1):
            add(C.box('S2 tun end lo', (0.05, D, WEB_Z - 0.03 - ZB), (xe, 0, (ZB + WEB_Z - 0.03) / 2), P, coll, bevel=0.008))
            add(C.box('S2 tun end hi', (0.05, D, ZB + H - WEB_Z - 0.03), (xe, 0, (WEB_Z + 0.03 + ZB + H) / 2), P, coll, bevel=0.008))
        for xd in (3.4, 5.2):
            add(C.cyl('S2 duct', 0.09, 0.3, (xd, 0.35, ZB + H + 0.15), M['steel'], coll, seg=32))
        # tunnel stands on its cabinet: legs hidden by cabinet; frame rails
        for sy in (-1, 1):
            add(C.box('S2 tun rail', (L + 0.1, 0.06, 0.06), (xm, sy * (D / 2 + 0.01), ZB - 0.03), M['anod'], coll))
        add(C.box('S2 tun riser', (L - 0.2, D - 0.2, ZB - 0.55), (xm, 0, (0.55 + ZB) / 2), P, coll, bevel=0.01))
        # ---------------- laminator: nip pair + liner roll above
        self.nip_top = add(C.cyl('S2 nip top', 0.12, 1.5, (X_LAM, 0, WEB_Z + 0.006 + 0.12), M['rubber'], coll, axis='Y', seg=64))
        self.nip_bot = add(C.cyl('S2 nip bottom', 0.12, 1.5, (X_LAM, 0, WEB_Z - 0.12), M['steel'], coll, axis='Y', seg=64))
        self.lroll = add(C.tube_mesh('S2 liner roll', 0.22, 0.05, WEB_W, coll, M['liner'], seg=64, axis='Y'))
        self.lroll.location = (X_LAM - 0.3, 0, 1.80)
        for sy in (-1, 1):
            side('S2 lam plate', X_LAM - 0.12, 0.6, 1.55, sy)
        pts = C.catmull([Vector((X_LAM - 0.3 + 0.215, 0, 1.76)), Vector((X_LAM - 0.06, 0, 1.45)),
                         Vector((X_LAM - 0.04, 0, WEB_Z + 0.2)), Vector((X_LAM, 0, WEB_Z + 0.008))], 10)
        bm, _ = C.ribbon_bm(pts, (0, 1, 0), WEB_W - 0.04, 0.004)
        add(C.mesh_object('S2 liner web', bm, coll, M['liner'], smooth=False))
        # ---------------- inspection bar
        add(C.box('S2 insp bar', (0.1, 1.6, 0.09), (X_INSP, 0, WEB_Z + 0.26), M['anod'], coll, bevel=0.01))
        for sy in (-1, 1):
            add(C.box('S2 insp post', (0.06, 0.06, 0.82), (X_INSP, sy * 0.80, 0.55 + 0.41), M['anod'], coll))
        # ---------------- slitter: 4 blades on a shaft over an anvil roll
        add(C.cyl('S2 anvil', 0.08, 1.5, (X_SLIT, 0, WEB_Z - 0.08), M['steel'], coll, axis='Y', seg=48))
        add(C.cyl('S2 knife shaft', 0.025, 1.6, (X_SLIT, 0, WEB_Z + 0.07), M['steel'], coll, axis='Y', seg=24))
        self.blades = []
        for i in range(4):
            y = (i - 1.5) * (STRIP_W + gap(X_SLIT))
            b = add(C.cyl('S2 blade', 0.10, 0.006, (X_SLIT, y, WEB_Z + 0.07), M['polish'], coll, axis='Y', seg=64))
            self.blades.append(b)
        for sy in (-1, 1):
            side('S2 slit plate', X_SLIT, 0.5, 0.85, sy)
        # ---------------- rewind: 5 narrow white rolls on one shaft
        self.rw = []
        for i in range(5):
            ob = add(C.tube_mesh('S2 rewind%d' % i, 0.1, 0.03, STRIP_W - 0.004, coll, M['white'], seg=64, axis='Y'))
            ob.location = (X_RW, strip_y(i, X_RW), Z_RW)
            self.rw.append(ob)
        add(C.cyl('S2 rw shaft', 0.03, 1.72, (X_RW, 0, Z_RW), M['steel'], coll, axis='Y', seg=24))
        for sy in (-1, 1):
            side('S2 rw plate', X_RW, 0.75, 0.8, sy, y=0.86)
            add(C.box('S2 rw bearing', (0.14, 0.08, 0.14), (X_RW, sy * 0.91, Z_RW), M['anod'], coll, bevel=0.01))
        # ---------------- web (rebuilt per frame: unwind radius and rewind radius change)
        self.web = add(C.empty_mesh_object('S2 web', coll, M['web']))
        self.strips = [add(C.empty_mesh_object('S2 strip%d' % i, coll, M['web'])) for i in range(5)]
        # ---------------- lights
        self.rig = C.studio_rig(coll, (4.6, 0.0, 1.0), 4.5, k=0.40, prefix='S2_')
        uv = C.hexlin(C.PAL['uv'])
        self.slit_lights = [
            C.area_light('S2_slitUV', coll, (T0 + 0.12, 0, WEB_Z + 0.1), (T0 - 0.4, 0, WEB_Z), 0.1, 1.3, 60.0, uv, spread=70),
            C.area_light('S2_slitHeat', coll, (T1 - 0.12, 0, WEB_Z + 0.1), (T1 + 0.4, 0, WEB_Z), 0.1, 1.3, 40.0, (1.0, 0.55, 0.22), spread=70),
        ]
        fl = C.shadow_floor(coll, 0.0, size=80, name='S2_floor')
        # review 1 #21: catcher trimmed to the line's footprint (its far edge showed as a faint plane)
        fl.scale = (10.6 / 80.0, 2.6 / 80.0, 1.0)
        fl.location = (4.6, 0.0, 0.0)
        self.spot, self.lift = C.contact_shadow(coll, fl, (4.6, 0.0, 0.0), height=5.5, spot_w=3300.0, lift_w=11000.0, cone=100, soft=2.0)
        # ---------------- X window fade on every material
        for m in M.values():
            self.window_fade(m)
        # review 2 #13: the catcher gets the same window (faded cabinets still cast shadows, which ran
        # as a faint strip to both frame edges in the close-up)
        self.m_floor = fl.data.materials[0]
        self.window_fade(self.m_floor)
        # ---------------- camera
        self.cam = C.new_camera('S2_Cam', coll, 50)
        self.apply_geometry(33)
        bpy.context.view_layer.update()
        pts = C.box_pts(4.62, 0, 1.0, 9.3, 1.75, 2.0)
        tK, dK = C.fit_frac(sc, self.cam, pts, (5.0, 0, 0.9), 38.0, 31.0, 50.0, fw=0.79, fh=0.78)
        tE, dE = C.fit_frac(sc, self.cam, pts, (5.0, 0, 0.9), 42.0, 31.0, 50.0, fw=0.79, fh=0.78)
        # review 1 #10: the close-up looks down at el 22-24 so the web reads as a surface (clear PET
        # glints, resin pool, glossy amber band, violet spill at the tunnel entry); key at el 31 so the
        # five strips and rewind rolls read
        self.K = [
            (16, ((1.6, 0.05, 1.02), -10.0, 22.0, 6.6, 50.0)),
            (24, ((2.4, 0.05, 1.02), -5.0, 23.5, 6.75, 50.0)),
            (33, (tK, 38.0, 31.0, dK, 50.0)),
            (44, (tE, 42.0, 31.0, dE, 50.0)),
        ]

    # ------------------------------------------------------------------ materials
    def window_fade(self, mat):
        nt = mat.node_tree
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        d = C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', sep['X'], C.ctrl(nt, 'CTRL_xc', 4.6)))
        hw = C.ctrl(nt, 'CTRL_hw', 9.0)
        fac = C.maprange(nt, d, C.mnode(nt, 'ADD', hw, 0.3), hw)     # review 2 #10: 0.3 band, clean cut
        # bottom window (close-up only): cabinets fade downward instead of crossing the frame bottom
        zb = C.ctrl(nt, 'CTRL_zb', -5.0)
        fz = C.maprange(nt, sep['Z'], C.mnode(nt, 'SUBTRACT', zb, 0.32), zb)
        C.fade_holdout(mat, C.mnode(nt, 'MULTIPLY', fac, fz), ctrl_alpha=False)

    def mat_web(self):
        """Web look by world X: clear PET -> glossy amber (coater) -> satin pale amber (tunnel) -> pale
        white (liner, after the nip). Scroll streaks move with the web; CTRL_insp = inspection line x."""
        mat = bpy.data.materials.new('S2 web')
        nt, N, L = C._nodes(mat)
        out = N.new('ShaderNodeOutputMaterial')
        p = N.new('ShaderNodeBsdfPrincipled')
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        x, y = sep['X'], sep['Y']
        coated = C.mnode(nt, 'MULTIPLY', C.maprange(nt, x, X_COAT + 0.01, X_COAT + 0.03, interp='LINEAR'),
                         C.maprange(nt, C.mnode(nt, 'ABSOLUTE', y), WEB_W / 2 - 0.045, WEB_W / 2 - 0.055, interp='LINEAR'))
        cure = C.maprange(nt, x, X_T0 + 0.1, 5.5, interp='SMOOTHSTEP')
        lam = C.maprange(nt, x, X_LAM - 0.005, X_LAM + 0.02, interp='LINEAR')
        # scroll streaks (low contrast, along U)
        cx = nt.nodes.new('ShaderNodeCombineXYZ')
        L.new(C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', x, C.ctrl(nt, 'CTRL_scroll', 0.0)), 1.5), cx.inputs['X'])
        L.new(C.mnode(nt, 'MULTIPLY', y, 60.0), cx.inputs['Y'])
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 1.0
        nz.inputs['Detail'].default_value = 2.0
        L.new(cx.outputs[0], nz.inputs['Vector'])
        streak = C.maprange(nt, nz.outputs['Fac'], 0.3, 0.7, 0.93, 1.0, interp='LINEAR')

        def mixc(fac, a, b):
            m = N.new('ShaderNodeMix')
            m.data_type = 'RGBA'
            L.new(fac, m.inputs['Factor'])
            for k, v in (('A', a), ('B', b)):
                if isinstance(v, tuple):
                    m.inputs[k].default_value = (*v, 1)
                else:
                    L.new(v, m.inputs[k])
            return m.outputs['Result']
        col = mixc(coated, C.hexlin('#dfe9ec'), C.hexlin(C.PAL['amber']))
        col = mixc(C.mnode(nt, 'MULTIPLY', coated, cure), col, C.hexlin('#e7bf86'))
        col = mixc(lam, col, C.hexlin('#e9ebe6'))
        cm = N.new('ShaderNodeMix')
        cm.data_type = 'RGBA'
        cm.blend_type = 'MULTIPLY'
        cm.inputs['Factor'].default_value = 1.0
        L.new(col, cm.inputs['A'])
        g = N.new('ShaderNodeCombineColor')
        for k in ('Red', 'Green', 'Blue'):
            L.new(streak, g.inputs[k])
        L.new(g.outputs[0], cm.inputs['B'])
        L.new(cm.outputs['Result'], p.inputs['Base Color'])
        rough = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MULTIPLY', coated, cure), 0.40), 0.05)
        rough = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', lam, 0.12), rough)
        L.new(rough, p.inputs['Roughness'])
        # clear PET before the coater and at the uncoated edges; opaque-ish once coated / laminated
        trans = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', 1.0, coated), C.mnode(nt, 'SUBTRACT', 1.0, lam))
        # review 2 #10: the clear PET is fully transmissive with a weak coat (it read as a blue-grey flag)
        L.new(trans, p.inputs['Transmission Weight'])
        L.new(C.mnode(nt, 'SUBTRACT', 1.0, C.mnode(nt, 'MULTIPLY', trans, 0.85)), p.inputs['Coat Weight'])
        p.inputs['Specular IOR Level'].default_value = 0.35
        L.new(C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', cure, 0.3), 0.02), p.inputs['Coat Roughness'])
        # inspection line
        il = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', x, C.ctrl(nt, 'CTRL_insp', 7.0))), 0.022, 0.006, interp='SMOOTHSTEP')
        p.inputs['Emission Color'].default_value = (*C.hexlin(C.PAL['cool']), 1)
        L.new(C.mnode(nt, 'MULTIPLY', il, C.ctrl(nt, 'CTRL_inspon', 0.0)), p.inputs['Emission Strength'])
        L.new(p.outputs[0], out.inputs['Surface'])
        return mat

    def mat_window(self):
        """Frosted slot window: an opaque emissive diffuser, violet (UV) in the first half, warm (oven)
        in the second, so the glow reads on the light page too."""
        mat = C.pbr('S2 slot window', '#c9c6d6', rough=0.3)
        nt = mat.node_tree
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        t = C.maprange(nt, sep['X'], 4.15, 4.45, interp='SMOOTHSTEP')
        m = nt.nodes.new('ShaderNodeMix')
        m.data_type = 'RGBA'
        nt.links.new(t, m.inputs['Factor'])
        m.inputs['A'].default_value = (*C.hexlin(C.PAL['uv']), 1)
        m.inputs['B'].default_value = (1.0, 0.42, 0.12, 1)
        nt.links.new(m.outputs['Result'], p.inputs['Emission Color'])
        nt.links.new(m.outputs['Result'], p.inputs['Base Color'])
        nt.links.new(C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', t, -2.0), 6.0), p.inputs['Emission Strength'])
        return mat

    # ------------------------------------------------------------------ per frame
    def apply_geometry(self, f):
        ru, rr = r_unw(f), r_rw(f)
        self.unw.data  # noqa
        s = ru / 0.45
        self.unw.scale = (s, 1, s)
        # main web: unwind top -> idler -> backing roll top -> straight to the slitter
        pts = C.catmull([Vector((X_UNW, 0, Z_UNW + ru + 0.002)), Vector((X_UNW + 0.35, 0, Z_UNW + ru - 0.02)),
                         Vector((1.15, 0, 1.30 + 0.052)), Vector((1.5, 0, WEB_Z + 0.06)),
                         Vector((X_COAT, 0, WEB_Z + 0.001))], 10)
        pts += [Vector((X_COAT + (X_SLIT - X_COAT) * i / 60, 0, WEB_Z)) for i in range(1, 61)]
        bm, _ = C.ribbon_bm(pts, (0, 1, 0), WEB_W, 0.004)
        C.rebuild(self.web, bm, smooth=False)
        for i, ob in enumerate(self.strips):
            sp = []
            for k in range(25):
                x = X_SLIT + (X_RW - X_SLIT) * k / 24
                t = k / 24
                z = C.lerp(WEB_Z, Z_RW + rr + 0.002, C.smoothstep(t))
                sp.append(Vector((x, strip_y(i, x), z)))
            bm, _ = C.ribbon_bm(sp, (0, 1, 0), STRIP_W, 0.004)
            C.rebuild(ob, bm, smooth=False)
        for ob in self.rw:
            ob.scale = (rr / 0.1, 1, rr / 0.1)
            ob.rotation_euler = (0, f * V / rr, 0)
        self.unw.rotation_euler = (0, f * V / ru, 0)
        for ob, r in ((self.back, 0.18), (self.comma, 0.12), (self.nip_top, 0.12), (self.nip_bot, 0.12), (self.idler, 0.05)):
            ob.rotation_euler = (0, f * V / r, 0)
        self.lroll.rotation_euler = (0, -f * V / 0.22, 0)

    def apply(self, f):
        self.apply_geometry(f)
        st = C.cam_keys_apply(self.cam, f, self.K, ease=lambda x, a, b: C.trap(x, a, b, acc=0.35))   # review 2 #15
        xc, hw = win(f, st)
        ins = C.lerp(6.9, 7.6, C.ramp(f, 34, 39))
        on = C.ramp(f, 33.5, 34.5) * (1 - C.ramp(f, 38.5, 39.5))
        for m in list(self.M.values()) + [self.m_floor]:
            C.set_ctrls(m, CTRL_xc=xc, CTRL_hw=hw, CTRL_scroll=f * V, CTRL_insp=ins, CTRL_inspon=4.0 * on,
                        CTRL_zb=C.lerp(0.66, -1.5, C.smoothstep(C.lin(f, 28.5, 32.2))))
        # the contact-shadow spot follows the window so no shadow reaches past the faded ends
        self.spot.location.x = xc
        rad = min(hw + 0.5, 6.5)
        self.spot.data.spot_size = 2 * math.atan(rad / 5.5)


def build(coll, **kw):
    return CoatShot(coll)
