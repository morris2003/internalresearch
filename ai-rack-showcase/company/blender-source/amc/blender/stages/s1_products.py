"""Shot 'products' (S1, frames 0-20, key 9): the film family as a product still life (1 u = 10 cm).

White roll on a stainless core in two U-cradle posts; its tail runs toward the camera along the floor
and its free end splays into base / adhesive / release liner (edge pulses liner cyan, adhesive amber,
base warm white). Front-left: five pastel clean sheets fanned (deck p.8). Front-right: a grey satin
balance-film sheet bent into a U trough (deck p.8). Back-right: a glossy black roll with a tan core and
a flat tail (deck p.5; it is not named). Contact shadow only, no floor.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

R_ROLL, W_ROLL, Z_ROLL, Y_ROLL = 0.75, 2.0, 0.90, 0.35
ROLL_ROT = 16.0                  # roll group turned so the tail's side edge shows
THK = 0.008                      # layer thickness (exaggerated from 0.004 so the splay reads)
SPLAY = 0.34                     # length of the splayed end


def tail_len(f):
    """Tail length measured from the roll's underside: the part in front of the roll is 0.35 -> 1.1."""
    return R_ROLL + C.lerp(0.35, 1.1, C.ramp(f, 0, 8))


def splay_amt(f):
    return C.ramp(f, 5, 12)


def base_path(s):
    """Centre line of the stacked tail at arc length s: leaves the roll bottom toward -Y, settles on
    the floor over 0.4 u."""
    y = Y_ROLL - s
    z0 = Z_ROLL - R_ROLL
    t = C.clamp01(s / 0.42)
    z = z0 * (1 - C.smootherstep(t)) + 0.0005
    return y, z


def layer_path(k, Lt, sp, n=56):
    """k = 0 base (bottom, longest), 1 adhesive, 2 liner (top, curls up)."""
    Lk = max(0.05, Lt - 0.08 * k)
    pts = []
    s0 = Lt - SPLAY
    ang = 0.0
    prev = None
    for i in range(n + 1):
        s = Lk * i / n
        y, z = base_path(s)
        z += THK * (k + 0.5)
        if s > s0 and k > 0:
            u = C.smoothstep((s - s0) / SPLAY)
            z += sp * u * (0.08 * k)          # review 2 #17: liner 0.16 above the base (was 0.12)
        pts.append(Vector((0.0, y, z)))
    if k == 2 and sp > 0:
        # curl the liner tip up to 35 deg over its last 0.40 (review 1 #18: the 0.26 curl did not read)
        CURL = 0.40
        out = []
        cur = None
        for i, p in enumerate(pts):
            s = Lk * i / n
            if s < Lk - CURL or cur is None:
                out.append(p)
                cur = p
                continue
            a = math.radians(35.0) * sp * C.smoothstep((s - (Lk - CURL)) / CURL)
            ds = (p - pts[i - 1]).length
            cur = cur + Vector((0, -math.cos(a), math.sin(a))) * ds
            out.append(cur)
        pts = out
    return pts, Lk


def mat_roll(name, color, rough=0.5, rings=True, coat=0.0):
    mat = C.pbr(name, color, rough=rough, coat=coat, sheen=0.15)
    nt = mat.node_tree
    p = C.principled(nt)
    if rings:
        sep = C.separate(nt, C.position(nt, 'OBJECT'))
        r = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['Y'], sep['Y']), C.mnode(nt, 'MULTIPLY', sep['Z'], sep['Z'])))
        w = nt.nodes.new('ShaderNodeTexWave')
        w.wave_type = 'RINGS'
        w.inputs['Scale'].default_value = 1.0
        w.inputs['Distortion'].default_value = 0.6
        cx = nt.nodes.new('ShaderNodeCombineXYZ')
        nt.links.new(C.mnode(nt, 'MULTIPLY', r, 70.0), cx.inputs['X'])
        nt.links.new(cx.outputs[0], w.inputs['Vector'])
        col = hexcol = C.hexlin(color) if isinstance(color, str) else color
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(C.mnode(nt, 'MULTIPLY', w.outputs['Fac'], 0.10), mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*col, 1)
        mx.inputs['B'].default_value = (*[c * 0.7 for c in col], 1)
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
    return mat


def mat_layer(name, color, rough, transmission=0.0, coat=0.0, pulse=(1, 1, 1)):
    """Film layer with an emissive edge band (CTRL_emit) at its free end (UV.x near CTRL_end) and
    along its side cut edges."""
    mat = C.pbr(name, color, rough=rough, transmission=transmission, coat=coat, coat_rough=0.04)
    nt = mat.node_tree
    p = C.principled(nt)
    uv = nt.nodes.new('ShaderNodeUVMap')
    sep = C.separate(nt, uv.outputs[0])
    endb = C.maprange(nt, C.mnode(nt, 'SUBTRACT', C.ctrl(nt, 'CTRL_end', 1.0), sep['X']), 0.05, 0.0, interp='SMOOTHSTEP')
    side = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', sep['Y'], 0.5)), 0.488, 0.5, interp='SMOOTHSTEP')
    # side glow only on the splayed part
    sideb = C.mnode(nt, 'MULTIPLY', side, C.maprange(nt, C.mnode(nt, 'SUBTRACT', C.ctrl(nt, 'CTRL_end', 1.0), sep['X']), SPLAY, SPLAY * 0.5, interp='SMOOTHSTEP'))
    band = C.mnode(nt, 'MAXIMUM', endb, sideb)
    p.inputs['Emission Color'].default_value = (*pulse, 1)
    nt.links.new(C.mnode(nt, 'MULTIPLY', band, C.ctrl(nt, 'CTRL_emit', 0.0)), p.inputs['Emission Strength'])
    return mat


class ProductsShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        steel = C.mat_ss('P steel')
        self.m_roll = mat_roll('P white roll', '#e8e9e6', rough=0.5)
        # --- white roll on its core and posts
        self.roll = C.tube_mesh('P roll', R_ROLL, 0.205, W_ROLL, coll, self.m_roll, seg=128)
        self.roll.location = (0, Y_ROLL, Z_ROLL)
        core = C.tube_mesh('P core', 0.2, 0.165, W_ROLL + 0.3, coll, steel, seg=64)
        core.location = (0, Y_ROLL, Z_ROLL)
        self.objs = [self.roll, core]
        self.grp = C.new_empty('P roll group', coll)
        self.grp.rotation_euler = (0, 0, math.radians(ROLL_ROT))
        for sx in (-1, 1):
            x = sx * 1.08
            cr = C.tube_mesh('P cradle', 0.27, 0.202, 0.06, coll, steel, seg=48, a0=math.pi * 1.0, a1=math.pi * 2.0)
            cr.location = (x, Y_ROLL, Z_ROLL)
            post = C.cyl('P post', 0.035, Z_ROLL - 0.27, (x, Y_ROLL, (Z_ROLL - 0.27) / 2), steel, coll, seg=24)
            foot = C.box('P foot', (0.12, 0.34, 0.025), (x, Y_ROLL, 0.0125), steel, coll, bevel=0.006)
            self.objs += [cr, post, foot]
        # --- tail layers: base (white), adhesive (amber, translucent), liner (milky clear)
        self.m_layers = [
            mat_layer('P base', '#e6e7e3', 0.45, pulse=(1.0, 0.86, 0.66)),
            mat_layer('P adhesive', '#e8b46a', 0.08, transmission=0.55, coat=0.6, pulse=(1.0, 0.55, 0.12)),
            mat_layer('P liner', '#eef3f6', 0.12, transmission=0.25, coat=0.3, pulse=C.ACCENT_CYAN),
        ]
        self.layers = [C.empty_mesh_object('P layer%d' % k, coll, m) for k, m in enumerate(self.m_layers)]
        for ob in self.objs + self.layers:
            ob.parent = self.grp
        # --- clean sheets, fanned (bottom to top: pink, blue, lavender, yellow, white)
        self.sheets = []
        # palette darkened / saturated a little: flat sheets face the key and AgX bleaches pastels
        cols = [('pink', '#e47aa3'), ('blue', '#6fa6c7'), ('lav', '#8a76cf'), ('yellow', '#c8c03c'), ('white', '#d6d6d2')]
        for i, (c, hx) in enumerate(cols):
            m = C.pbr('P sheet ' + c, hx, rough=0.62, spec=0.22, sheen=0.05)
            ob = C.box('P sheet %d' % i, (1.0, 1.0, 0.012), (0, 0, 0), m, coll, bevel=0.003)
            self.sheets.append(ob)
        self.SHEET0 = Vector((-2.35, -0.95, 0.0))
        # --- balance film: U trough, axis along Y (the arc reads from the camera)
        m_bal = C.mat_balance('P balance')
        bal = C.tube_mesh('P balance film', 0.55, 0.54, 1.4, coll, m_bal, seg=64,
                          a0=math.radians(270 - 60), a1=math.radians(270 + 60), axis='X')
        bal.rotation_euler = (0, 0, math.radians(90 - 12))
        bal.location = (2.2, -0.75, 0.55 + 0.003)
        self.objs.append(bal)
        self.bal = bal
        # --- black roll with tan core and flat tail (back right)
        m_blk = C.pbr('P black film', C.PAL['tbdb'], rough=0.2, coat=0.7, coat_rough=0.07)
        m_tan = C.pbr('P cardboard', '#b58a5a', rough=0.75)
        self.black = C.new_empty('P black roll', coll)
        self.black.location = (2.35, 1.7, 0)
        self.black.rotation_euler = (0, 0, math.radians(-22))
        br = C.tube_mesh('P black body', 0.55, 0.18, 2.4, coll, m_blk, seg=128)
        br.location = (0, 0, 0.55)
        br.parent = self.black
        bc = C.tube_mesh('P black core', 0.18, 0.14, 2.43, coll, m_tan, seg=64)
        bc.location = (0, 0, 0.55)
        bc.parent = self.black
        bm, _ = C.ribbon_bm([Vector((0, -0.02 - 1.25 * i / 20, 0.0035)) for i in range(21)], (1, 0, 0), 2.4, 0.007)
        bt = C.mesh_object('P black tail', bm, coll, m_blk, smooth=False)
        bt.parent = self.black
        self.objs += [br, bc, bt]
        # --- lights, contact shadow
        fl = C.shadow_floor(coll, 0.0, size=60, name='P_floor')
        self.rig = C.studio_rig(coll, (0.0, 0.0, 0.6), 2.2, k=0.36, prefix='P_')
        C.contact_shadow(coll, fl, (0.0, 0.2, 0.0), height=7.0, spot_w=2300.0, lift_w=8500.0, cone=80, soft=1.4)
        C.light_exclude(self.rig['violet'], [self.bal], 'P_violet_excl')
        # --- camera
        self.cam = C.new_camera('P_Cam', coll, 35)
        self.apply_geometry(9)
        bpy.context.view_layer.update()
        pts = C.bbox_points(self.objs + self.sheets)
        pts += [Vector((0, Y_ROLL - 1.2, 0.0))]
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, -0.2, 0.6), -18.0, 24.0, 35.0, fw=0.72, fh=0.70)
        tB, dB = C.fit_frac(sc, self.cam, pts, (0, -0.2, 0.6), 6.0, 22.0, 35.0, fw=0.72, fh=0.70)
        a = math.radians(ROLL_ROT)
        tail_end = (math.sin(a) * (1.0 - Y_ROLL), Y_ROLL - math.cos(a) * 1.0, 0.1)
        tC = C.lerpv(tB, tail_end, 0.4)
        # 12-20: ease toward the tail end; the push stops at x0.88 (x0.8 put the sheet fan and the
        # balance film across the frame edges during the dissolve)
        self.K = [
            (0, (tA, -18.0, 24.0, dA, 35.0)),
            (12, (tB, 6.0, 22.0, dB, 35.0)),
            (20, (tC, 8.0, 21.5, dB * 0.88, 35.0)),
        ]

    def apply_geometry(self, f):
        Lt = tail_len(f)
        sp = splay_amt(f)
        for k, ob in enumerate(self.layers):
            pts, Lk = layer_path(k, Lt, sp)
            bm, _ = C.ribbon_bm(pts, (1, 0, 0), W_ROLL - 0.02 * k, THK * 0.9)
            C.rebuild(ob, bm, smooth=False)
            C.set_ctrl(self.m_layers[k], 'CTRL_end', Lk)
        # edge pulses: liner cyan 5-8, adhesive amber 7-10, base warm white 9-12
        def pulse(a, b):
            m = (a + b) / 2
            return 1.2 * (C.ramp(f, a, m) - C.ramp(f, m, b))
        # review 2 #17: a stronger cyan liner edge glint 6-8 that settles to a faint cyan edge, so the
        # splay reads as three layers (cyan / amber / white) at 390 px
        C.set_ctrl(self.m_layers[2], 'CTRL_emit', 3.2 * pulse(5.5, 9.0) + 0.9 * C.ramp(f, 7.0, 9.0))
        C.set_ctrl(self.m_layers[1], 'CTRL_emit', pulse(7, 10))
        C.set_ctrl(self.m_layers[0], 'CTRL_emit', pulse(9, 12))
        # roll turns as it unwinds
        self.roll.rotation_euler = (-(Lt - 0.35) / R_ROLL, 0, 0)
        # sheet fan 85 % -> 100 %
        fan = C.lerp(0.85, 1.0, C.ramp(f, 0, 8))
        for i, ob in enumerate(self.sheets):
            a = math.radians(-9.0 * i * fan)
            off = Vector((0.16 * i, 0.05 * i, 0.0)) * fan
            ob.location = self.SHEET0 + off + Vector((0, 0, 0.006 + 0.0125 * i))
            ob.rotation_euler = (0, 0, a + math.radians(14))

    def apply(self, f):
        self.apply_geometry(f)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return ProductsShot(coll)
