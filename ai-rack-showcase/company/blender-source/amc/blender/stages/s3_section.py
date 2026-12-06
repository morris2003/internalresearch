"""Shot 'section' (S3, frames 53-68, key 62): a floating cut block of the lavender clean sheet
(1 u ~ 330 um, strongly enlarged; layer ratios per the TWM598403U example: liner 0.15, adhesive
0.075, base 0.30, cleaning 0.675). Three needles with their axes in the front cut plane dip into the
cleaning layer (never into the base), and come out clean: their debris stays on the walls of the V
notches left in the cut face (patent fig 4A / 4B). The slab ends fade along X, the needles fade upward
(HOLDOUT). No ground, no floor.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

SX, SY = 4.0, 1.6
Y_FACE = -SY / 2
LAYERS = [('liner', 0.15), ('adhesive', 0.075), ('base', 0.30), ('clean', 0.675)]
TOP = sum(t for _, t in LAYERS)
Z_CLEAN0 = TOP - 0.675
XN = (-1.0, 0.0, 1.0)
RN = 0.07
HALF = math.radians(18.0)
HC = RN / math.tan(HALF)          # cone height 0.215
DMAX = 0.42
NL = 2.0                           # needle length


def tip_z(f, i=0):
    d = 0.06 * i                   # slight stagger between the three needles
    z = TOP + 0.15
    z += (-0.15 - DMAX) * C.ramp(f, 55 + d, 58 + d)
    z += (DMAX + 0.6) * C.ramp(f, 60 + d, 63 + d)
    return z


def needle_r(z, zt):
    """Needle radius at height z for tip height zt."""
    h = z - zt
    if h <= 0:
        return 0.0
    return min(RN, h * math.tan(HALF))


def notch_r(z, w):
    """Residual V notch (scale 0.8 of the inserted cone), weight w 0..1."""
    zt = TOP - 0.8 * DMAX
    if z <= zt or w <= 0:
        return 0.0
    rt = 0.8 * RN * 1.25
    return w * rt * min(1.0, (z - zt) / (TOP - zt))


class SectionShot(C.Shot):
    exposure = -0.6

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        self.mats = {}
        cols = {'liner': ('#eef3f6', dict(rough=0.08, transmission=0.55, coat=0.6)),
                'adhesive': ('#e9c58e', dict(rough=0.1, transmission=0.35, coat=0.5)),
                'base': ('#e8eaec', dict(rough=0.22, coat=0.3)),
                'clean': ('#9784d4', dict(rough=0.66, sheen=0.1, spec=0.3))}
        z = 0.0
        self.layer_obs = {}
        for nm, t in LAYERS:
            col, kw = cols[nm]
            m = C.pbr('S3s ' + nm, col, **kw)
            if nm == 'clean':
                self.add_dots(m)
            fac = C.soft_mask(m.node_tree, 'axis', 'WORLD', axis='X', d0=1.4, d1=2.0, absolute=True)
            C.fade_holdout(m, fac, ctrl_alpha=False)
            self.mats[nm] = m
            if nm != 'clean':
                ob = C.box('S3s ' + nm, (SX, SY, t), (0, 0, z + t / 2), m, coll)
                self.layer_obs[nm] = ob
            z += t
        self.clean = C.empty_mesh_object('S3s clean', coll, self.mats['clean'])
        # cavity cutter (rebuilt per frame), boolean on the cleaning layer
        self.cutter = C.empty_mesh_object('S3s cutter', coll)
        self.cutter.hide_render = True
        self.cutter.display_type = 'WIRE'
        bo = self.clean.modifiers.new('cavity', 'BOOLEAN')
        bo.operation = 'DIFFERENCE'
        bo.solver = 'EXACT'
        bo.object = self.cutter
        # needles: bright metal, fade upward along their length
        self.m_needle = C.pbr('S3s needle', '#e4e6e9', rough=0.3, metal=1.0, aniso=0.5)
        fac = C.soft_mask(self.m_needle.node_tree, 'axis', 'WORLD', axis='Z', d0=TOP + 0.7, d1=TOP + 1.3)
        C.fade_holdout(self.m_needle, fac, ctrl_alpha=False)
        self.needles = []
        for i, x in enumerate(XN):
            prof = [(0.0, 0.0), (RN * 0.15, HC * 0.15), (RN, HC), (RN, NL)]
            ob = C.lathe('S3s needle%d' % i, prof, coll, self.m_needle, seg=48, cap=True, sharp=50)
            self.needles.append(ob)
        # debris grains
        self.m_debris = C.pbr('S3s debris', '#3a3c41', rough=0.5, metal=0.35)
        proto = C.proto_sphere('S3s grain proto', coll, None, subdiv=2)
        self.grains = C.point_cloud('S3s grains', coll, proto, self.m_debris)
        self.gspec = []
        for i in range(3):
            n = 11 + int(C.hash01(i, 77) * 4)
            for g in range(n):
                h = 0.02 + 0.17 * C.hash01(i, g, 1)                    # height above the tip
                a = math.radians(-170 + 160 * C.hash01(i, g, 2))       # front half (faces the camera)
                r = 0.015 + 0.02 * C.hash01(i, g, 3)
                side = -1 if C.hash01(i, g, 5) < 0.5 else 1
                self.gspec.append((i, h, a, r, side, C.hash01(i, g, 4)))
        # lights: rims on the slab edges
        self.rig = C.studio_rig(coll, (0, 0, TOP * 0.6), 2.0, k=0.34, prefix='S3s_')
        self.cam = C.new_camera('S3s_Cam', coll, 85)
        pts = C.box_pts(0, 0, TOP / 2 + 0.2, 3.5, SY, TOP + 0.4)
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, 0, TOP), 24.0, 14.0, 85.0, fw=0.72, fh=0.8)
        tB, dB = C.fit_frac(sc, self.cam, pts, (0, 0, TOP), 30.0, 14.0, 85.0, fw=0.72, fh=0.8)
        self.K = [(53, (tA, 24.0, 14.0, dA, 85.0)), (68, (tB, 30.0, 14.0, dB, 85.0))]

    def add_dots(self, mat):
        """Sparse lighter dots (organic particles in the cleaning resin) on every face."""
        nt = mat.node_tree
        p = C.principled(nt)
        vo = nt.nodes.new('ShaderNodeTexVoronoi')
        vo.inputs['Scale'].default_value = 7.0
        nt.links.new(C.position(nt, 'OBJECT'), vo.inputs['Vector'])
        sepc = nt.nodes.new('ShaderNodeSeparateColor')
        nt.links.new(vo.outputs['Color'], sepc.inputs[0])
        keep = C.mnode(nt, 'GREATER_THAN', sepc.outputs[0], 0.55)
        dot = C.mnode(nt, 'MULTIPLY', C.maprange(nt, vo.outputs['Distance'], 0.16, 0.10, interp='SMOOTHSTEP'), keep)
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(dot, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin('#9784d4'), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#d6ccf4'), 1)
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])

    def apply(self, f):
        tz = [tip_z(f, i) for i in range(3)]
        zmin = [min(tip_z(g, i) for g in (58.5, 59, 60)) for i in range(3)]
        # inserted depth (needle in the material) and residual notch weight
        wres = [C.ramp(f, 60 + 0.06 * i, 61.5 + 0.06 * i) for i in range(3)]
        dent = [C.clamp01((TOP - tz[i]) / 0.15) for i in range(3)]
        # cleaning layer with dimples around the entry points
        def zfun(x, y):
            dz = 0.0
            for i, xn in enumerate(XN):
                k = max(dent[i] * 0.045, 0.018 * wres[i])
                if k <= 0:
                    continue
                d2 = (x - xn) ** 2 + (y - Y_FACE) ** 2
                dz -= k * math.exp(-d2 / 0.05)
            return dz
        bm = C.grid_slab_bm(SX, SY, 160, 32, Z_CLEAN0, TOP, zfun, top_only=True)
        C.rebuild(self.clean, bm, smooth=False)
        # cutter: per needle, r(z) = max(needle, notch) revolved about the needle axis
        cb = bmesh.new()
        seg = 40
        for i, xn in enumerate(XN):
            zt = min(tz[i], TOP - 0.8 * DMAX) - 0.002
            if tz[i] >= TOP and wres[i] <= 0:
                continue
            zs = [zt + (TOP + 0.15 - zt) * k / 24 for k in range(25)]
            rings = []
            for z in zs:
                r = max(needle_r(z, tz[i]) * (1.0 if tz[i] < TOP else 0.0), notch_r(z, wres[i]))
                r = max(r, 1e-4)
                rings.append([cb.verts.new((xn + r * math.cos(2 * math.pi * k / seg), Y_FACE + r * math.sin(2 * math.pi * k / seg), z)) for k in range(seg)])
            for A, B in zip(rings, rings[1:]):
                for k in range(seg):
                    k2 = (k + 1) % seg
                    cb.faces.new((A[k], A[k2], B[k2], B[k]))
            cb.faces.new(list(reversed(rings[0])))
            cb.faces.new(rings[-1])
        C.rebuild(self.cutter, cb, smooth=False)
        # needles
        for i, ob in enumerate(self.needles):
            ob.location = (XN[i], Y_FACE, tz[i])
        # debris: on the tip until the needle starts to withdraw, then left on the notch wall
        pts, rad = [], []
        zn = TOP - 0.8 * DMAX                 # notch bottom
        for (i, h, a, r, side, u) in self.gspec:
            zt_now = tz[i]
            # review 1 #22: final place spread up the notch walls (patent fig 4B), never below the notch tip
            hn = C.clamp01((h - 0.02) / 0.17)
            zc = zn + (0.12 + 0.78 * hn) * (TOP - zn)
            q = Vector((XN[i] + side * notch_r(zc, 1.0) * (0.78 + 0.2 * u), Y_FACE - r * 0.45, zc))
            if f < 60 + 0.06 * i:
                rr = needle_r(zt_now + h, zt_now) + r * 0.35
                p = Vector((XN[i] + rr * math.cos(a), Y_FACE + rr * math.sin(a), zt_now + h))
                if f >= 58:
                    # settle onto the notch wall during the hold
                    p = p.lerp(q, C.ramp(f, 58, 60))
            else:
                p = q
            pts.append(p)
            rad.append(r)
        C.set_points(self.grains, pts, rad)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return SectionShot(coll)
