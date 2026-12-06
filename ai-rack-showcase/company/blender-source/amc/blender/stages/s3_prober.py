"""Shot 'prober' (S3, frames 40-57): wafer probing with a vertical probe card, then in-situ cleaning.

A green probe card with a black ceramic head and a 6 x 3 array of vertical needles. The black chuck
holds a wafer with tiny aluminium pads; on an arm 2.1 to +X sits a platform with the lavender clean
sheet (4 layers at its edge). Two touchdowns load the tips with debris (CTRL_dirt), one die step in
between; the stage slides -2.1 and the platform rises until the tips meet the lavender surface.
Card, chuck and platform fade radially around the needle axis (r 1.0 -> 1.4, HOLDOUT): nothing
reaches the frame edge and there is no floor. Ref: deck p.9 CP drawing (type choice: vertical).
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

TIP_Z = 0.62
HEAD_Z0 = 0.88
PITCH = 0.14
NX, NY = 6, 3
NEEDLES = [((i - (NX - 1) / 2) * PITCH, (j - (NY - 1) / 2) * PITCH) for j in range(NY) for i in range(NX)]


TRAVEL = 0.08      # review 2 #1: overdrive travel 0.25 -> 0.08


def stage_pose(f):
    """(x, z) of the stage group (z 0 = touchdown on the needle tips). Review 1 #8: the chuck rises
    into frame from below, so the coat -> prober midpoint (42) is mostly card and needles.
    Review 2 #1 (light-page pops): every vertical move is 2 frames long and starts on an integer frame,
    so each rendered step is half the 0.08 travel: rise 40.5-43.8 (as approved in review 2), touchdown 44-46, lower 46-48 (die step
    46-48), second touchdown 48-50, lower 50-52; the slide 50.5-54.5 has a trapezoid speed profile (even
    steps); platform rise 53.2-55."""
    z = -TRAVEL - 1.2 * (1.0 - C.smootherstep(C.ramp(f, 40.5, 43.8)))   # hidden below the emerge band at 42
    z += TRAVEL * (C.ramp(f, 44.0, 46.0) - C.ramp(f, 46.0, 48.0))
    z += TRAVEL * (C.ramp(f, 48.0, 50.0) - C.ramp(f, 50.0, 52.0))
    z += TRAVEL * C.ramp(f, 53.2, 55.0)
    x = 0.28 * C.ramp(f, 46.0, 48.0)
    x += -2.38 * C.trap(f, 50.5, 54.5)
    return x, z


def chuck_vis(f):
    """1 -> 0 as the chuck centre leaves the needle axis: no sliver after the slide."""
    x, _ = stage_pose(f)
    return 1.0 - C.ramp(abs(x), 0.8, 2.0)


def dirt(f):
    return 0.5 * C.ramp(f, 45.0, 46.0) + 0.5 * C.ramp(f, 49.0, 50.0)


def needle_bm(bm, x, y, r=0.012, z0=HEAD_Z0, z1=TIP_Z, cone=0.04, seg=16):
    prof = [(0.0, z1), (r * 0.25, z1 + cone * 0.12), (r, z1 + cone), (r, z0)]
    rings = []
    for (rr, z) in prof:
        rings.append([bm.verts.new((x + rr * math.cos(2 * math.pi * k / seg), y + rr * math.sin(2 * math.pi * k / seg), z)) for k in range(seg)])
    for A, B in zip(rings, rings[1:]):
        for k in range(seg):
            k2 = (k + 1) % seg
            bm.faces.new((A[k], A[k2], B[k2], B[k]))
    bm.faces.new(rings[-1])
    return bm


CAM_AZ = 20.0


Z_EMERGE = (TIP_Z - 0.78, TIP_Z - 0.52)     # world z: stage parts below fade out (they rise into view)


def radial_fade(mat, au=0.80, av=2.3, p=4.0, d0=0.80, extra=None, vis=False):
    """Fade around the needle axis in a frame turned to the camera: across the view (u) the parts
    fade between |u| 0.82 and 1.02 (short band: dark parts must not smear on the light page); along
    the view (v) the band is far away, so the chuck and card front walls stay visible. HOLDOUT."""
    nt = mat.node_tree
    sep = C.separate(nt, C.position(nt, 'WORLD'))
    ca, sa = math.cos(math.radians(CAM_AZ)), math.sin(math.radians(CAM_AZ))
    u = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['X'], ca), C.mnode(nt, 'MULTIPLY', sep['Y'], sa))
    v = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['X'], -sa), C.mnode(nt, 'MULTIPLY', sep['Y'], ca))
    eu = C.mnode(nt, 'POWER', C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'DIVIDE', u, au)), p)
    ev = C.mnode(nt, 'POWER', C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'DIVIDE', v, av)), p)
    d = C.mnode(nt, 'POWER', C.mnode(nt, 'ADD', eu, ev), 1.0 / p)
    fac = C.maprange(nt, d, 1.0, d0)
    if extra is not None:
        fac = C.mnode(nt, 'MULTIPLY', fac, extra(nt, sep))
    if vis:
        # review 2 #1: uniform holdout factor (deterministic) that clears the chuck once it is off-axis
        fac = C.mnode(nt, 'MULTIPLY', fac, C.ctrl(nt, 'CTRL_vis', 1.0))
    C.fade_holdout(mat, fac, ctrl_alpha=False)
    return mat


def emerge(nt, sep):
    return C.maprange(nt, sep['Z'], Z_EMERGE[0], Z_EMERGE[1])


def chuck_wall(nt, sep):
    """Chuck: only a short band of its side wall below the rim (object z 0.15 = top), fading downward."""
    oz = C.separate(nt, C.position(nt, 'OBJECT'))['Z']
    return C.mnode(nt, 'MULTIPLY', C.maprange(nt, oz, 0.065, 0.115), emerge(nt, sep))


class ProberShot(C.Shot):
    exposure = -0.6

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        self.mats = []
        # ---------------- probe card (fixed)
        m_pcb = radial_fade(C.pbr('S3 pcb', C.PAL['pcb'], rough=0.45, coat=0.3))
        m_head = radial_fade(C.pbr('S3 ceramic head', '#1b1c1f', rough=0.4))
        m_gold = radial_fade(C.pbr('S3 gold ring', C.PAL['gold'], rough=0.25, metal=1.0))
        C.cyl('S3 card', 1.6, 0.05, (0, 0, 1.025), m_pcb, coll, seg=128)
        C.tube_mesh('S3 card ring', 0.62, 0.55, 0.004, coll, m_gold, seg=96, axis='Z').location = (0, 0, 0.998)
        C.box('S3 head', (0.9, 0.5, 0.12), (0, 0, HEAD_Z0 + 0.06), m_head, coll, bevel=0.012)
        # needles: bright metal, tips darken with CTRL_dirt
        self.m_needle = self.mat_needle()
        bm = bmesh.new()
        for (x, y) in NEEDLES:
            needle_bm(bm, x, y)
        C.mesh_object('S3 needles', bm, coll, self.m_needle, smooth=True, sharp_angle=50)
        # debris grains on the tip cones (fixed positions; radius 0 until dirt reaches them)
        self.m_debris = C.pbr('S3 debris', '#3d3f44', rough=0.55, metal=0.3)
        proto = C.proto_sphere('S3 grain proto', coll, None, subdiv=2)
        self.grains = C.point_cloud('S3 grains', coll, proto, self.m_debris)
        self.gr = []
        for n, (x, y) in enumerate(NEEDLES):
            for g in range(12):
                h = C.hash01(n, g, 3)
                zz = TIP_Z + 0.004 + 0.034 * C.hash01(n, g, 1) ** 0.8
                rc = 0.012 * (zz - TIP_Z) / 0.04 + 0.002
                a = 2 * math.pi * C.hash01(n, g, 2)
                rad = 0.006 + 0.006 * C.hash01(n, g, 4)
                self.gr.append((Vector((x + rc * math.cos(a), y + rc * math.sin(a), zz)), rad, h))
        # ---------------- stage: chuck + wafer + arm + cleaning platform
        self.stage = C.new_empty('S3 stage', coll)
        D0 = 0.87      # review 2 #1: short fade band on the stage parts (<= 15 % of the window radius)
        m_anod = radial_fade(C.mat_anod('S3 anod'), extra=emerge, d0=D0)
        # review 1 #8: dark grey anodised chuck with a rim highlight, only a short band of wall in frame
        m_chuck = radial_fade(C.pbr('S3 chuck', '#2a2e35', rough=0.28, metal=0.5, coat=0.4, coat_rough=0.12), extra=chuck_wall, d0=D0, vis=True)
        m_ss = radial_fade(C.mat_ss('S3 steel'), extra=emerge, d0=D0, vis=True)
        m_waf = radial_fade(C.mat_wafer('S3 wafer', pitch=0.28, die_r=1.28, bumps=1.0, bump_pitch=PITCH, base='#5a616f', metal=0.3, rough=0.32), extra=emerge, d0=D0, vis=True)
        self.vis_mats = [m_chuck, m_ss, m_waf]
        wz = TIP_Z      # wafer top at stage z 0
        ob = C.cyl('S3 chuck', 1.5, 0.3, (0, 0, wz - 0.03 - 0.15), m_chuck, coll, seg=128, bevel=0.012)
        ob.parent = self.stage
        ob = C.cyl('S3 chuck plate', 1.5, 0.02, (0, 0, wz - 0.02), m_ss, coll, seg=128)
        ob.parent = self.stage
        waf = C.cyl('S3 wafer', 1.35, 0.01, (0, 0.07, wz - 0.005), m_waf, coll, seg=160)
        waf.parent = self.stage
        ob = C.box('S3 arm', (0.9, 0.3, 0.12), (1.65, 0, wz - 0.25), m_anod, coll, bevel=0.01)
        ob.parent = self.stage
        ob = C.box('S3 platform', (0.86, 0.86, 0.22), (2.1, 0, wz - 0.08 - 0.11), m_anod, coll, bevel=0.012)
        ob.parent = self.stage
        layers = [('liner', '#eef3f6', 0.012, dict(rough=0.1, transmission=0.4, coat=0.5)),
                  ('adhesive', '#e8c48a', 0.008, dict(rough=0.1, coat=0.6)),
                  ('base', '#e8eaec', 0.02, dict(rough=0.25)),
                  ('clean', C.PAL['lav'], 0.04, dict(rough=0.65, sheen=0.3))]
        z = wz - 0.08
        for nm, col, t, kw in layers:
            m = radial_fade(C.pbr('S3 sheet ' + nm, col, **kw), extra=emerge, d0=D0)
            ob = C.box('S3 sheet ' + nm, (0.8, 0.8, t), (2.1, 0, z + t / 2), m, coll)
            ob.parent = self.stage
            z += t
        # ---------------- lights (no floor: everything fades radially)
        self.rig = C.studio_rig(coll, (0, 0, TIP_Z), 1.0, k=0.45, prefix='S3_')
        # ---------------- camera: 85 mm, el 5.5 (review 1 #8): the wafer face reads as a band with its die
        # grid and pads, the needle array spans ~40 % of the width
        self.cam = C.new_camera('S3_Cam', coll, 85)
        EL = 5.5
        pts = C.box_pts(0, 0, (HEAD_Z0 + TIP_Z + 0.12) / 2, 0.9, 0.5, HEAD_Z0 + 0.12 - TIP_Z)
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, 0, TIP_Z), CAM_AZ, EL, 85.0, fw=0.40, fh=0.9, recenter=False)
        self.K = [
            (40, ((0, 0, TIP_Z + 0.06), CAM_AZ, EL, dA * 1.03, 85.0)),
            (43, ((0, 0, TIP_Z + 0.04), CAM_AZ, EL, dA, 85.0)),
            (54, ((0, 0, TIP_Z + 0.0), CAM_AZ, EL, dA * 0.92, 85.0)),
            (57, ((0, 0, TIP_Z + 0.0), CAM_AZ, EL, dA * 0.90, 85.0)),
        ]

    def mat_needle(self):
        mat = C.pbr('S3 needle', '#d9dcdf', rough=0.16, metal=1.0)
        nt = mat.node_tree
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        tip = C.maprange(nt, sep['Z'], TIP_Z + 0.11, TIP_Z + 0.03, interp='SMOOTHSTEP')
        d = C.mnode(nt, 'MULTIPLY', tip, C.ctrl(nt, 'CTRL_dirt', 0.0))
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(d, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin('#d9dcdf'), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#2a2b2f'), 1)     # dirt 0.5 mid grey, 1 dark grey
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
        nt.links.new(C.mnode(nt, 'ADD', 0.16, C.mnode(nt, 'MULTIPLY', d, 0.4)), p.inputs['Roughness'])
        return mat

    def apply(self, f):
        x, z = stage_pose(f)
        self.stage.location = (x, 0, z)
        dd = dirt(f)
        C.set_ctrl(self.m_needle, 'CTRL_dirt', dd)
        cv = chuck_vis(f)
        for m in self.vis_mats:
            C.set_ctrl(m, 'CTRL_vis', cv)
        pts, rad = [], []
        for (p, r, h) in self.gr:
            k = C.clamp01((dd - h * 0.95) / 0.08)
            if k > 0:
                pts.append(p)
                rad.append(r * k)
        C.set_points(self.grains, pts, rad)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return ProberShot(coll)
