"""Shot 'dice' (S5, frames 90-116, key 108), 1 u = 10 cm.

The ground wafer (device side up, 10 x 10 die grid) on pale-blue UV dicing tape in a stainless ring
frame on a black chuck. Review 4 #2: 90-92.5 the camera is the S4 metal camera (lowered by the wafer-top
difference: the two wafers project to the same ellipse), then it moves to the top-down key by 95.5; the
ring frame, tape, clamps and chuck grow outward from just under the wafer edge by a hard radial holdout
(93.5-100.0) and are wiped from the outside in (108.05-113.0); review 4 #3: 108-116 the camera pulls back
x1.1 and re-aims so the wafer sits on the S6 glass panel's screen centre (108.05-116). The clear front BG tape peels off from the +X edge (93-95.5); a blade cuts the
first set of streets (95-98, serpentine, the blade rides the current street's leading end); the whole
table turns 90 deg (98-99.5) and the second set is cut (99.5-102); the blade unit retreats and fades.
UV (101-105): the tape and the kerfs glow violet (opaque carriers), the tape goes matte; faint violet
stays in the kerfs until 109. Pick: a hidden ejector tents the tape under die 1 (105-106), the collet
lands and lifts the die (107-111, fading as it rises); die 2 the same, quicker (109-112). Each picked
die leaves a square of bare blue tape. Generic industry flow (blade dicing chosen).
"""
import math

import bmesh
import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector

from lib import common as C
from stages import s4_grind as S4

P = 0.3
R_W = 1.5
TOP = 0.0                    # tape top surface (table frame)
WT = 0.035
DIE1 = (0.15, 0.15)          # table-frame die centres
DIE2 = (0.45, 0.15)
NSTREET = 11
BLADE_R = 0.30
# review 3 #4 / #5, review 4 #2 #3 #5: the ring frame, tape, clamps, chuck and the catcher are revealed / removed
# by a radial holdout (world XY radius from the chuck axis) with a HARD edge (RR_W 0.02; pass 5 had a 0.12 soft
# band from r 1.56, which left a soft pale tape ring around the wafer at 90-91 and 112-114). It starts / ends
# just under the wafer edge (r 1.48 < R_W 1.50), grows 93.5-100.0 (area-linear; review: 92.0-96.5, which put
# the pale tape and the bright ring on the dark page into 94-95 together with the camera landing: dD 19-22)
# and wipes from the outside in 108.05-113.0 (from 113 only the wafer is left).
RR0, RR1, RR_W = 1.48, 2.5, 0.02
RR_GROW = (93.5, 100.0)
RR_WIPE = (108.05, 113.0)   # review: 109.5-113.0; starts right after key 108 so 109-113 each take <= 15 (dark page)
RR_ACC = (0.2, 0.0)        # trapezoid acc of the grow / the wipe (the wipe is area-linear)
RR1W = 2.38              # wipe start radius (ring frame outer edge 2.35, clamps to 2.31)
# review 4 #2: 90-95.5 the dice camera follows the shared handover path (stages/s4_grind.handover_pose): the
# metal camera lowered by the wafer-top difference, so both wafers project to the same ellipse (a wafer stays a
# wafer), ending on the top-down key at 95.5
TOP_AT = 95.5
# review 4 #3: 108-116 the camera pulls back (x PULL) and re-aims so the wafer sits on the S6 glass panel's
# projected centre (measured from the S6 camera at 114-116, tests/r6/proj116.py) and inside its square
PULL = (108.05, 116.0)     # review: 110-116 x1.12; starting right after key 108 spreads it (dD <= 14.6 on 109-113)
PULL_K = 1.1
PANEL_C = (0.463, 0.485)   # wafer centre on screen at 116: the S6 panel's chuck centre (tests/r6/proj116.py)


def ring_radius(f):
    """(ring radius, lead radius) of the radial holdout. Review 4 #5: the revealed AREA grows / shrinks evenly (r^2
    linear in a gentle trapezoid), so the bright steel ring does not arrive or leave in one rendered step (pass 5: r
    linear, the ring between 93 and 94). The wipe starts at RR1W (just outside the ring frame and the clamps:
    nothing of the ring materials lies beyond it), so no wipe time is spent on empty radius; the chuck and the
    catcher lead by 0.3 from r 2.5 (their contact shadow reaches past the ring)."""
    if f < RR_GROW[1]:
        g = C.trap(f, *RR_GROW, acc=RR_ACC[0])
        r = math.sqrt(RR0 * RR0 + (RR1 * RR1 - RR0 * RR0) * g)
        return r, r
    if f > RR_WIPE[0]:
        g = 1.0 - C.trap(f, *RR_WIPE, acc=RR_ACC[1])
        return (math.sqrt(RR0 * RR0 + (RR1W * RR1W - RR0 * RR0) * g),
                math.sqrt(RR0 * RR0 + (RR1 * RR1 - RR0 * RR0) * g) - 0.3)
    return 9.0, 9.0


def radial_mask(m):
    nt = m.node_tree
    sep = C.separate(nt, C.position(nt, 'WORLD'))
    r = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['X'], sep['X']), C.mnode(nt, 'MULTIPLY', sep['Y'], sep['Y'])))
    R = C.ctrl(nt, 'CTRL_rr', 9.0)
    C.fade_holdout(m, C.maprange(nt, r, C.mnode(nt, 'ADD', R, RR_W), R), ctrl_alpha=False)
    return m


def table_rot(f):
    return math.radians(-90.0 * (1 - C.ramp(f, 98, 99.5)))


def pass_state(f, a, b):
    """(i, u, dir) for a pass cutting NSTREET streets between frames a and b."""
    if f <= a:
        return -1, 0.0, 1
    if f >= b:
        return NSTREET, 1.0, 1
    s = (f - a) / (b - a) * NSTREET
    i = min(int(s), NSTREET - 1)
    u = s - i
    return i, u, (1 if i % 2 == 0 else -1)


def front_x(u, d):
    return (-1.55 + 3.1 * u) if d > 0 else (1.55 - 3.1 * u)


# review 1 #5 / #15: the collet appears only after the tilt (100.5-105.5), starts 0.9 above the die,
# the die rises once (0.9) and fades with the collet; die 2 starts after die 1 is gone (one collet).
PICKS = [  # t_on, collet descent a-b, tent a-b, tent down a-b, lift a-b, fade a-b, collet fade-in a-b
    dict(on=(105.0, 106.6), down=(105.4, 106.8), tent=(106.0, 106.8), relax=(108.0, 108.8), lift=(107.0, 108.6), fade=(108.8, 109.6)),
    dict(on=(109.6, 110.6), down=(109.8, 110.7), tent=(110.0, 110.6), relax=(111.2, 111.8), lift=(110.8, 111.8), fade=(111.8, 112.6)),
]


def pick_state(f, k):
    """Per die: (tent 0..1, die lift z, collet z above die top, collet alpha, die alpha)."""
    P_ = PICKS[k]
    tent = C.ramp(f, *P_['tent']) * (1 - C.ramp(f, *P_['relax']))
    lift = 0.9 * C.ramp(f, *P_['lift'])
    collet = 0.9 * (1 - C.ramp(f, *P_['down']))
    out = 1 - C.ramp(f, *P_['fade'])
    return tent, lift, collet, C.ramp(f, *P_['on']) * out, out


class DiceShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        self.table = C.new_empty('S5 table', coll)
        anod = C.mat_anod('S5 anod')
        ss = C.mat_steel('S5 steel', tint=C.hexlin('#8e9398'), rough=0.4, aniso=0.5)
        cer = C.pbr('S5 porous', '#8f8c86', rough=0.8, bump=0.25, bump_scale=160.0, bump_dist=0.003)
        self.m_chuck = C.mat_anod('S5 chuck anod')      # review 3 #5: its own mask leads the ring wipe (no exposed wall)
        ob = C.cyl('S5 chuck', 2.0, 0.4, (0, 0, -0.012 - 0.2), self.m_chuck, coll, seg=128, bevel=0.012)
        ob.parent = self.table
        ob = C.cyl('S5 porous', 1.85, 0.004, (0, 0, -0.011), cer, coll, seg=128)
        ob.parent = self.table
        # dicing tape (polar grid, tents under picked dies)
        self.m_tape = C.pbr('S5 dicing tape', '#8dbbe3', rough=0.12, transmission=0.2, coat=0.4,
                            emit=C.PAL['uv'], emit_strength=0.0)
        self.tape = C.empty_mesh_object('S5 tape', coll, self.m_tape)
        self.tape.parent = self.table
        self.tape_grid()
        # ring frame
        self.ring = C.mesh_object('S5 ring frame', self.ring_bm(), coll, ss, smooth=True, sharp_angle=40)
        self.ring.parent = self.table
        for k in range(4):
            a = math.radians(45 + 90 * k)
            ob = C.box('S5 clamp', (0.22, 0.14, 0.06), (2.2 * math.cos(a), 2.2 * math.sin(a), 0.045), anod, coll, bevel=0.01,
                       rot=(0, 0, a))
            ob.parent = self.table
        # wafer: device side up, kerfs by shader, picked-die holes
        self.m_waf = self.mat_wafer()
        self.wafer = C.cyl('S5 wafer', R_W, WT, (0, 0, TOP + WT / 2), self.m_waf, coll, seg=192)
        self.wafer.parent = self.table
        # picked dies (appear in place from 105 / 109, the wafer hides their cells)
        self.m_die = C.mat_wafer('S5 die', pitch=P, die_r=9.0, bumps=0.7, bump_pitch=0.05, line=0.0001)
        self.m_die = C.fade_holdout(self.m_die, None, ctrl_alpha=True)
        self.dies = []
        for (x, y) in (DIE1, DIE2):
            ob = C.box('S5 die', (P - 0.025, P - 0.025, WT), (x, y, TOP + WT / 2), self.m_die, coll)
            ob.parent = self.table
            self.dies.append(ob)
        # front BG tape (peels from the +X edge)
        self.m_bg = C.pbr('S5 BG tape', C.PAL['bgtape'], rough=0.06, transmission=0.88, coat=0.3, spec=0.3)
        C.attr_alpha(self.m_bg, 'peelu', 0.5, 0.95)
        C.fade_holdout(self.m_bg, None, ctrl_alpha=True)
        self.bg = C.empty_mesh_object('S5 BG tape', coll, self.m_bg)
        self.bg.parent = self.table
        # blade unit (world space; rides the street's leading end). Review 2 #3: a dicing spindle seen
        # from above, never a box on a post on a disc: a long black-anodised spindle along +Y ending in
        # a blade cover (a cross-bar straddling the upper half of the blade); the blade shows only as a
        # thin bright arc below the cover and two short edge lines beside it.
        self.blade_unit = C.new_empty('S5 blade unit', coll)
        self.m_bh = C.fade_holdout(C.mat_anod('S5 spindle'), None, ctrl_alpha=True)
        self.m_bss = C.fade_holdout(C.mat_ss('S5 spindle flange'), None, ctrl_alpha=True)
        self.m_blade = self.mat_blade()
        C.box('S5 blade cover', (0.52, 0.16, 0.36), (0, 0, 0.15), self.m_bh, coll, bevel=0.025).parent = self.blade_unit
        C.cyl('S5 flange', 0.135, 0.03, (0, 0.095, 0.0), self.m_bss, coll, axis='Y', seg=48).parent = self.blade_unit
        C.cyl('S5 spindle', 0.11, 0.9, (0, 0.11 + 0.45, 0.0), self.m_bh, coll, axis='Y', seg=64, bevel=0.03).parent = self.blade_unit
        self.blade = C.cyl('S5 blade', BLADE_R, 0.012, (0, 0, 0), self.m_blade, coll, axis='Y', seg=96)
        self.blade.parent = self.blade_unit
        # collet (one, reused for both picks): rubber tip + stainless shaft fading upward
        self.collet = C.new_empty('S5 collet', coll)
        self.collet.parent = self.table
        self.m_ctip = C.fade_holdout(C.mat_rubber('S5 collet tip'), None, ctrl_alpha=True)
        self.m_cshaft = C.mat_ss('S5 collet shaft')
        fac = C.soft_mask(self.m_cshaft.node_tree, 'axis', 'OBJECT', axis='Z', d0=0.18, d1=0.5)
        C.fade_holdout(self.m_cshaft, fac, ctrl_alpha=True)
        C.box('S5 collet tip', (0.26, 0.26, 0.05), (0, 0, 0.025), self.m_ctip, coll, bevel=0.008).parent = self.collet
        sh = C.cyl('S5 collet shaft', 0.04, 2.0, (0, 0, 1.0), self.m_cshaft, coll, seg=24)
        sh.data.transform(Matrix.Translation((0, 0, 0)))
        sh.parent = self.collet
        sh.location = (0, 0, 0.05 + 1.0)
        sh.data.transform(Matrix.Translation((0, 0, 0)))
        # shaft fade measured from its own base: shift mesh so the object origin is the shaft bottom
        sh.data.transform(Matrix.Translation((0, 0, 1.0)))
        sh.location = (0, 0, 0.05)
        # lights + contact shadow
        self.rig = C.studio_rig(coll, (0, 0, 0.0), 2.4, k=0.36, prefix='S5_')
        fl = C.shadow_floor(coll, -0.42, size=40, name='S5_floor')
        C.contact_shadow(coll, fl, (0, 0, 0), height=6.0, spot_w=1550.0, lift_w=7000.0, cone=70, soft=0.9)
        self.ring_mats = [radial_mask(m) for m in (anod, ss, cer, self.m_tape)]
        self.lead_mats = [radial_mask(m) for m in (self.m_chuck, fl.data.materials[0])]   # chuck + catcher
        # camera
        self.cam = C.new_camera('S5_Cam', coll, 50)
        pts = C.cyl_pts(0, 0, -0.1, 0.05, 2.35, n=24)
        # review 4 #2: the top-down key and the metal key view, the same solve as stages/s4_grind (shared path)
        self.H = S4.handover_fits(sc, self.cam)
        tA, dA = self.H['tA'], self.H['dA']
        # (review 4 #2: the el-55 opening of pass 5 is gone; 90-92.5 use the metal camera, see camera())
        wpts = C.cyl_pts(0, 0, 0.0, 0.035, R_W, n=24)
        tB, dB = C.fit_frac(sc, self.cam, pts, (0, 0, 0), 18.0, 46.0, 50.0, fw=0.73, fh=0.72)
        die1w = (DIE1[0], DIE1[1], 0.1)
        tC = C.lerpv(tB, die1w, 0.35)
        tC = (tC[0], tC[1], tC[2] - 0.12)       # review 2 #13: content sits higher, the shadow clears the bottom edge
        # review 2 #15: the tilt runs 98.0-107.0 at an even speed; #13: no push in on die 1 (the ring
        # frame and its contact shadow stay inside the frame), only a re-aim
        self.K = [(95.5, (tA, 0.0, 88.0, dA, 50.0)), (98.0, (tA, 0.0, 88.0, dA, 50.0)),
                  (107.0, (tB, 18.0, 46.0, dB, 50.0)), (112, (tC, 20.0, 46.0, dB * 1.0, 50.0)),
                  (116, (tC, 20.5, 46.0, dB * 0.995, 50.0))]
        # review 4 #3: the end pose: pulled back x PULL_K and re-aimed so the wafer centre sits at PANEL_C
        from stages.s6_carrier import place_on_screen
        C.cam_keys_apply(self.cam, 116, self.K)
        bpy.context.view_layer.update()
        xs = [world_to_camera_view(sc, self.cam, p).x for p in wpts]
        tE, dE = place_on_screen(sc, self.cam, wpts, 20.5, 46.0, 50.0, PANEL_C[0], PANEL_C[1], (max(xs) - min(xs)) / PULL_K)
        self.E = (tE, 20.5, 46.0, dE, 50.0)

    # ------------------------------------------------------------------ geometry builders
    def ring_bm(self):
        n = 256
        bm = bmesh.new()
        top_o, top_i, bot_o, bot_i = [], [], [], []
        for k in range(n):
            a = 2 * math.pi * k / n
            ro = 2.35
            if abs(math.sin(a)) * ro > 2.2:
                ro = 2.2 / abs(math.sin(a))
            for c in (0.0, math.pi):
                da = abs((a - c + math.pi) % (2 * math.pi) - math.pi)
                ro -= 0.1 * C.smoothstep((math.radians(4.5) - da) / math.radians(2.5))
            x, y = math.cos(a), math.sin(a)
            for lst, r, z in ((top_o, ro, 0.03), (top_i, 1.95, 0.03), (bot_o, ro, 0.0), (bot_i, 1.95, 0.0)):
                lst.append(bm.verts.new((x * r, y * r, TOP + 0.001 + z)))
        for k in range(n):
            j = (k + 1) % n
            bm.faces.new((top_i[k], top_o[k], top_o[j], top_i[j]))
            bm.faces.new((bot_i[j], bot_o[j], bot_o[k], bot_i[k]))
            bm.faces.new((top_o[k], bot_o[k], bot_o[j], top_o[j]))
            bm.faces.new((top_i[j], bot_i[j], bot_i[k], top_i[k]))
        return bm

    def tape_grid(self):
        self.tape_polar = []
        nr, na = 70, 160
        for i in range(nr + 1):
            r = 2.15 * (i / nr)
            for k in range(na):
                a = 2 * math.pi * k / na
                self.tape_polar.append((r * math.cos(a), r * math.sin(a)))
        self.nr, self.na = nr, na

    def tape_bm(self, tents):
        bm = bmesh.new()
        nr, na = self.nr, self.na
        top, bot = [], []
        for (x, y) in self.tape_polar:
            dz = 0.0
            for (cx, cy, h) in tents:
                if h <= 0:
                    continue
                d = max(abs(x - cx), abs(y - cy))
                dz = max(dz, h * C.smoothstep((0.36 - d) / 0.22))
            top.append(bm.verts.new((x, y, TOP + dz)))
            bot.append(bm.verts.new((x, y, TOP - 0.01 + dz)))
        for i in range(nr):
            for k in range(na):
                j = (k + 1) % na
                a, b, c, d = i * na + k, i * na + j, (i + 1) * na + j, (i + 1) * na + k
                if i == 0:
                    pass
                bm.faces.new((top[a], top[b], top[c], top[d]))
                bm.faces.new((bot[d], bot[c], bot[b], bot[a]))
        o = nr * na
        for k in range(na):
            j = (k + 1) % na
            bm.faces.new((top[o + k], bot[o + k], bot[o + j], top[o + j]))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        return bm

    def bg_bm(self, progress, lift):
        bm = bmesh.new()
        lay = bm.verts.layers.float.new('peelu')
        nr, na = 22, 96
        rows, us = [], []
        for i in range(nr + 1):
            r = 1.52 * i / nr
            ring, ur = [], []
            for k in range(na):
                a = 2 * math.pi * k / na
                p = Vector((r * math.cos(a), r * math.sin(a), TOP + WT + 0.012))
                q = C.peel_point(p, (1.52, 0, 0), (-1, 0, 0), progress, 0.12, math.radians(115))
                q.z += lift
                ring.append(q)
                ur.append(C.peel_u(p, (1.52, 0, 0), (-1, 0, 0), progress))
            rows.append(ring)
            us.append(ur)
        vt = [[bm.verts.new(p) for p in ring] for ring in rows]
        vb = [[bm.verts.new(p - Vector((0, 0, 0.01))) for p in ring] for ring in rows]
        for V in (vt, vb):
            for i in range(nr + 1):
                for k in range(na):
                    V[i][k][lay] = us[i][k]
        for i in range(nr):
            for k in range(na):
                j = (k + 1) % na
                for V, flip in ((vt, False), (vb, True)):
                    f = (V[i][k], V[i][j], V[i + 1][j], V[i + 1][k])
                    try:
                        bm.faces.new(tuple(reversed(f)) if flip else f)
                    except ValueError:
                        pass
        for k in range(na):
            j = (k + 1) % na
            bm.faces.new((vt[nr][k], vb[nr][k], vb[nr][j], vt[nr][j]))
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
        return bm

    # ------------------------------------------------------------------ materials
    def mat_wafer(self):
        mat = C.mat_wafer('S5 wafer', pitch=P, die_r=1.42, bumps=0.6, bump_pitch=0.05)
        nt = mat.node_tree
        N, L = nt.nodes, nt.links
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'OBJECT'))
        X, Y = sep['X'], sep['Y']

        def gl(c, w=0.0125):
            fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'ADD', C.mnode(nt, 'DIVIDE', c, P), 0.5))
            dd = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), P)
            return C.maprange(nt, dd, w + 0.002, w - 0.002, interp='LINEAR')

        def eq(a, b):
            n = N.new('ShaderNodeMath')
            n.operation = 'COMPARE'
            L.new(a, n.inputs[0])
            if isinstance(b, (int, float)):
                n.inputs[1].default_value = b
            else:
                L.new(b, n.inputs[1])
            n.inputs[2].default_value = 0.5
            return n.outputs[0]
        idxX = C.mnode(nt, 'ROUND', C.mnode(nt, 'DIVIDE', X, P))
        idxY = C.mnode(nt, 'ROUND', C.mnode(nt, 'DIVIDE', Y, P))
        # pass A: streets of constant X (table at -90 deg), index runs 5 -> -5, cut along +Y
        cA = C.ctrl(nt, 'CTRL_cA', 100.0)
        partA = C.mnode(nt, 'LESS_THAN', C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', Y, C.ctrl(nt, 'CTRL_xA', 0.0)), C.ctrl(nt, 'CTRL_dA', 1.0)), 0.0)
        cutA = C.mnode(nt, 'MAXIMUM', C.mnode(nt, 'GREATER_THAN', idxX, cA), C.mnode(nt, 'MULTIPLY', eq(idxX, cA), partA))
        # pass B: streets of constant Y (table at 0), index runs -5 -> 5, cut along +X
        cB = C.ctrl(nt, 'CTRL_cB', -100.0)
        partB = C.mnode(nt, 'LESS_THAN', C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', X, C.ctrl(nt, 'CTRL_xB', 0.0)), C.ctrl(nt, 'CTRL_dB', 1.0)), 0.0)
        cutB = C.mnode(nt, 'MAXIMUM', C.mnode(nt, 'LESS_THAN', idxY, cB), C.mnode(nt, 'MULTIPLY', eq(idxY, cB), partB))
        k = C.mnode(nt, 'MAXIMUM', C.mnode(nt, 'MULTIPLY', gl(X), cutA), C.mnode(nt, 'MULTIPLY', gl(Y), cutB))
        # kerf: dark slot, rough, violet emission under UV
        bc = p.inputs['Base Color'].links[0].from_socket
        mx = N.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        L.new(k, mx.inputs['Factor'])
        L.new(bc, mx.inputs['A'])
        mx.inputs['B'].default_value = (*C.hexlin('#0d0e12'), 1)
        L.new(mx.outputs['Result'], p.inputs['Base Color'])
        rs = p.inputs['Roughness'].links[0].from_socket
        L.new(C.mnode(nt, 'ADD', rs, C.mnode(nt, 'MULTIPLY', k, 0.5)), p.inputs['Roughness'])
        L.new(C.mnode(nt, 'SUBTRACT', 0.7, C.mnode(nt, 'MULTIPLY', k, 0.7)), p.inputs['Metallic'])
        p.inputs['Emission Color'].default_value = (*C.hexlin(C.PAL['uv']), 1)
        L.new(C.mnode(nt, 'MULTIPLY', k, C.ctrl(nt, 'CTRL_kerfuv', 0.0)), p.inputs['Emission Strength'])
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = 0.6
        bp.inputs['Distance'].default_value = 0.01
        bp.invert = True
        L.new(k, bp.inputs['Height'])
        if p.inputs['Normal'].links:
            L.new(p.inputs['Normal'].links[0].from_socket, bp.inputs['Normal'])
        L.new(bp.outputs['Normal'], p.inputs['Normal'])
        # picked-die holes (transparent: the bare blue tape shows)
        holes = None
        for i, (cx, cy) in enumerate((DIE1, DIE2)):
            hx = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', X, cx)), P / 2 + 0.001, P / 2 - 0.001, interp='LINEAR')
            hy = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', Y, cy)), P / 2 + 0.001, P / 2 - 0.001, interp='LINEAR')
            h = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'MULTIPLY', hx, hy), C.ctrl(nt, 'CTRL_hole%d' % (i + 1), 0.0))
            holes = h if holes is None else C.mnode(nt, 'MAXIMUM', holes, h)
        C.fade_holdout(mat, C.mnode(nt, 'SUBTRACT', 1.0, holes), ctrl_alpha=False, transparent=True)
        return mat

    def mat_blade(self):
        mat = C.pbr('S5 blade', '#9ea3a8', rough=0.3, metal=1.0, aniso=0.5, emit=C.ACCENT_CYAN, emit_strength=0.25)
        nt = mat.node_tree
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'OBJECT'))
        r = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['X'], sep['X']), C.mnode(nt, 'MULTIPLY', sep['Z'], sep['Z'])))
        band = C.maprange(nt, r, BLADE_R - 0.03, BLADE_R - 0.02, interp='LINEAR')
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(band, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin('#9ea3a8'), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#d3d7db'), 1)      # bright diamond rim: the arc reads
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
        nt.links.new(C.mnode(nt, 'ADD', 0.3, C.mnode(nt, 'MULTIPLY', band, 0.35)), p.inputs['Roughness'])
        return C.fade_holdout(mat, None, ctrl_alpha=True)

    # ------------------------------------------------------------------ per frame
    def apply(self, f):
        rr, rl = ring_radius(f)
        for m in self.ring_mats:
            C.set_ctrl(m, 'CTRL_rr', rr)
        for m in self.lead_mats:
            C.set_ctrl(m, 'CTRL_rr', rl)
        rot = table_rot(f)
        self.table.rotation_euler = (0, 0, rot)
        # BG tape peel 93-95.5, lift + fade 95-96.5
        prog = 4.1 * C.ramp(f, 93, 95.5)
        lift = 0.0
        if f < 96.3:
            C.rebuild(self.bg, self.bg_bm(prog, lift), smooth=True)
            self.bg.hide_render = False
        else:
            self.bg.hide_render = True
        C.set_ctrl(self.m_bg, 'CTRL_alpha', 1 - C.ramp(f, 94.6, 96.2))
        # dicing passes
        iA, uA, dA = pass_state(f, 95.0, 98.0)
        iB, uB, dB = pass_state(f, 99.5, 102.0)
        cA = 100.0 if iA < 0 else (-100.0 if iA >= NSTREET else 5 - iA)
        cB = -100.0 if iB < 0 else (100.0 if iB >= NSTREET else iB - 5)
        uv = C.ramp(f, 101, 103) * (1 - C.ramp(f, 103, 105))
        kerf = 2.4 * uv + 1.4 * C.ramp(f, 102, 103.5) * (1 - C.ramp(f, 108.5, 110.5))
        C.set_ctrls(self.m_waf, CTRL_cA=cA, CTRL_xA=front_x(uA, dA), CTRL_dA=dA,
                    CTRL_cB=cB, CTRL_xB=front_x(uB, dB), CTRL_dB=dB, CTRL_kerfuv=kerf)
        # tape: UV glow, glossy -> matte
        C.set_ctrl(self.m_tape, 'CTRL_emit', 0.45 * uv)
        pt = C.principled(self.m_tape.node_tree)
        pt.inputs['Roughness'].default_value = C.lerp(0.12, 0.5, C.ramp(f, 101, 105))
        pt.inputs['Coat Weight'].default_value = C.lerp(0.4, 0.0, C.ramp(f, 101, 105))
        # blade: rides the current street's leading end (world frame), lifts during the turn
        if f < 98:
            i, u, d = (max(iA, 0), uA if iA >= 0 else 0.0, dA)
        elif f < 99.5:
            i, u, d = (0, 0.0, 1)
        else:
            i, u, d = (min(max(iB, 0), NSTREET - 1), uB, dB)
        i = min(i, NSTREET - 1)
        yb = (i - 5) * P
        xb = front_x(u, d)
        zb = TOP + BLADE_R - 0.02
        # review 1 #5: after the last cut the unit lifts a little, retreats along +X and fades where it
        # stands (deterministic fade parts), inside the frame
        up = 0.6 * (1 - C.ramp(f, 94, 95)) + 0.5 * (C.ramp(f, 97.9, 98.5) - C.ramp(f, 99, 99.5)) + 0.15 * C.ramp(f, 101.4, 102.4)
        if f >= 102:
            xb = 1.55
        self.blade_unit.location = (xb + 0.3 * C.ramp(f, 101.4, 102.6), yb, zb + up)
        self.blade.rotation_euler = (0, f * 0.9, 0)
        ba = (1 - C.ramp(f, 101.3, 102.5)) * C.ramp(f, 94.5, 95.5)     # review 2 #8: hidden at the 92 handover
        for m in (self.m_bh, self.m_bss, self.m_blade):
            C.set_ctrl(m, 'CTRL_alpha', ba)
        self.blade_unit.hide_render = ba <= 0.001
        for ob in self.blade_unit.children:
            ob.hide_render = ba <= 0.001
        # picks
        tents = []
        col_z, col_xy, col_a = 9.0, DIE1, 0.0
        dfade = []
        for k, (cx, cy) in enumerate((DIE1, DIE2)):
            tent, lift, collet, alpha, dalpha = pick_state(f, k)
            t0 = PICKS[k]['tent'][0]
            tents.append((cx, cy, 0.08 * tent))
            die = self.dies[k]
            die.hide_render = f < t0 - 0.01 or dalpha <= 0.001
            C.set_ctrl(self.m_waf, 'CTRL_hole%d' % (k + 1), 1.0 if f >= t0 - 0.01 else 0.0)
            die.location = (cx, cy, TOP + WT / 2 + 0.08 * tent + lift)
            dfade.append(dalpha)
            if (k == 0 and f < PICKS[0]['fade'][1]) or (k == 1 and f >= PICKS[0]['fade'][1]):
                col_xy = (cx, cy)
                col_z = TOP + WT + 0.08 * tent + lift + collet
                col_a = alpha
        # one shared die material: die 1 fades out before die 2 is lifted (same alpha as the collet,
        # so the two form one fade group)
        C.set_ctrl(self.m_die, 'CTRL_alpha', dfade[0] if f < PICKS[0]['fade'][1] else dfade[1])
        C.rebuild(self.tape, self.tape_bm(tents), smooth=True)
        self.collet.location = (col_xy[0], col_xy[1], col_z)
        C.set_ctrl(self.m_ctip, 'CTRL_alpha', col_a)
        C.set_ctrl(self.m_cshaft, 'CTRL_alpha', col_a)
        self.collet.hide_render = col_a <= 0.001
        for ob in self.collet.children:
            ob.hide_render = col_a <= 0.001
        C.place_camera(self.cam, *self.camera(f))

    def camera(self, f):
        if f < TOP_AT:
            return S4.handover_pose(f, self.H)
        # review 1 #15 / review 2 #15: the tilt runs 98.0-107.0 with a trapezoid speed profile (even per-frame change)
        st = C.cam_keys_apply(self.cam, f, self.K, ease=lambda x, a, b: C.trap(x, a, b, acc=0.3))
        if f <= PULL[0]:
            return st
        # review 4 #3: pull back + re-aim onto the S6 panel's screen centre (PULL, trapezoid)
        u = C.trap(f, *PULL, acc=0.3)
        E = self.E
        return (C.lerpv(st[0], E[0], u), C.lerp(st[1], E[1], u), C.lerp(st[2], E[2], u),
                math.exp(C.lerp(math.log(st[3]), math.log(E[3]), u)), 50.0)

    def reg_points(self, f):
        """Review 4 #9 (qa REG): the registered part (the wafer rim, top and bottom) in world space."""
        return C.cyl_pts(0, 0, TOP, TOP + WT, R_W, n=48)


def build(coll, **kw):
    return DiceShot(coll)
