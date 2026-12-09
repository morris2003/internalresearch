"""Shot 'rail' (S2, 38-49): linear-guide cut-away after the abstract of patent TW202626248A (pat-10):
long rail, carriage, two loop channels, each with a load section between rail and carriage.

mm under a root scaled 0.1 (1 BU = 1 cm). The camera rides with the carriage (carriage frame = world),
the rail slides under it at 2.0 mm/frame (counterbored holes every 40 mm show it), balls circulate at
1.0 mm/frame in the carriage frame (load-row balls roll at half the carriage speed against the rail),
the two loops in mirrored sense. The carriage is cut horizontally through the ball centres (z = ZB): the
cut faces are clean light grey sections, so both loops read from above as race-track ovals either side
of the rail: inner straight = load row in the rail's side groove, outer straight = return channel 5 mm
outboard, semicircular turnarounds in the end caps. Load-row balls carry a faint cyan rim. 依專利示意.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

RAIL_W, RAIL_H = 15.0, 14.0
ZB = 10.0                      # ball centre plane = cut plane
BALL_R = 1.6
Y_LOAD = 8.7
Y_RET = Y_LOAD + 5.0
R_TURN = (Y_RET - Y_LOAD) / 2
X_TURN = 23.0
CAR_HW, CAR_IN = 17.0, 8.0
L_LOOP = 4 * X_TURN + 2 * math.pi * R_TURN
N_BALL = 31
PITCH = L_LOOP / N_BALL
V_RAIL, V_BALL = 2.0, 1.0      # mm / frame
S = 0.1                        # BU per mm


def loop_point(s, side):
    """Point on the loop (carriage frame, mm) at arc length s; side +1 / -1 (mirrored loops).
    s = 0 starts the load row at x = +X_TURN moving toward -X (with the rail)."""
    s = s % L_LOOP
    yc = side * (Y_LOAD + R_TURN)
    straight = 2 * X_TURN
    half = math.pi * R_TURN
    if s < straight:                                   # load row, +X -> -X
        return Vector((X_TURN - s, side * Y_LOAD, ZB)), True
    s -= straight
    if s < half:                                       # turnaround at -X (end cap), inner -> outer
        a = s / R_TURN
        return Vector((-X_TURN - R_TURN * math.sin(a), yc - side * R_TURN * math.cos(a), ZB)), False
    s -= half
    if s < straight:                                   # return row, -X -> +X
        return Vector((-X_TURN + s, side * Y_RET, ZB)), False
    s -= straight
    a = s / R_TURN                                     # turnaround at +X, outer -> inner
    return Vector((X_TURN + R_TURN * math.sin(a), yc + side * R_TURN * math.cos(a), ZB)), False


def mat_rail_fade(mat, x0=30.0 * S, x1=46.0 * S):
    """Alpha fades with |world X| (the rail continues beyond the subject)."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    g = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(g.outputs['Position'], sep.inputs[0])
    ax = C.mnode(N, L, 'ABSOLUTE', sep.outputs['X'])
    mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHERSTEP'
    mr.inputs['From Min'].default_value = x1
    mr.inputs['From Max'].default_value = x0
    L.new(ax, mr.inputs['Value'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(mr.outputs['Result'], mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def mat_ball_rim(name):
    """Polished chrome with a faint cyan rim (facing-based emission): the load-row balls."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.82, 0.83, 0.84), metal=1.0, rough=0.08)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.3
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (0.10, 0.75, 0.85, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', lw.outputs['Facing'], 2.0), 2.2), em.inputs['Strength'])
    add = N.new('ShaderNodeAddShader')
    L.new(p.outputs[0], add.inputs[0])
    L.new(em.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return m


def race_track_bm(side, width, z):
    pts = [loop_point(L_LOOP * i / 160.0, side)[0] for i in range(161)]
    for p in pts:
        p.z = z
    bm = C.ribbon_bm(pts, width, normal=(0, 0, 1))
    # ribbon_bm's faces point to -normal; the camera looks down at the channel, so face it up (a render shades either
    # side the same, but the real-time light bake lights the side the normal points to: down = the section face below)
    bmesh.ops.reverse_faces(bm, faces=bm.faces[:])
    return bm


class RailShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        root = C.new_empty('Rail_root', coll)
        root.scale = (S, S, S)
        self.root = root
        steel = C.mat_pbr('Rail steel', (0.62, 0.64, 0.66), metal=1.0, rough=0.22, rough_var=0.04,
                          stretch=(1.0, 40.0, 40.0), noise_scale=0.3, bump=0.01)
        rail_m = mat_rail_fade(C.mat_pbr('Rail steel fading', (0.60, 0.62, 0.64), metal=1.0, rough=0.24, rough_var=0.04,
                                         stretch=(1.0, 40.0, 40.0), noise_scale=0.3, bump=0.01))
        hole_m = mat_rail_fade(C.mat_pbr('Rail hole', (0.012, 0.013, 0.015), metal=0.6, rough=0.5))
        hole_rim = mat_rail_fade(C.mat_pbr('Rail counterbore', (0.30, 0.31, 0.33), metal=1.0, rough=0.35))
        section = C.mat_pbr('Section steel', (0.45, 0.46, 0.47), rough=0.5, metal=0.0)
        section_cap = C.mat_pbr('Section polymer', (0.10, 0.105, 0.11), rough=0.5)
        cap_m = C.mat_pbr('End cap polymer', (0.03, 0.031, 0.034), rough=0.55)
        channel = C.mat_pbr('Ball channel', (0.08, 0.085, 0.09), metal=0.6, rough=0.35)
        chrome = C.mat_pbr('Ball chrome', (0.82, 0.83, 0.84), metal=1.0, rough=0.08)
        rim = mat_ball_rim('Ball chrome load row')
        # rail (moves) with counterbored holes every 40 mm
        self.rail_e = C.parent_keep(C.new_empty('rail_e', coll), root)
        C.box_minmax('rail', (-130, -RAIL_W / 2, 0), (130, RAIL_W / 2, RAIL_H), rail_m, coll, bevel=0.8, parent=self.rail_e)
        for k in range(-3, 4):
            x = 40.0 * k
            C.cyl('rail_cb%d' % k, 3.75, 0.5, (x, 0, RAIL_H - 0.2), 'Z', hole_rim, coll, verts=32, parent=self.rail_e)
            C.cyl('rail_hole%d' % k, 2.6, 0.5, (x, 0, RAIL_H - 0.12), 'Z', hole_m, coll, verts=32, parent=self.rail_e)
        # rail side grooves (load-row raceways), as darker strips
        for sd in (-1, 1):
            C.box_minmax('rail_groove%d' % sd, (-130, sd * RAIL_W / 2 - 0.25, ZB - 1.0), (130, sd * RAIL_W / 2 + 0.25, ZB + 1.0),
                         mat_rail_fade(C.mat_pbr('Groove%d' % sd, (0.20, 0.21, 0.22), metal=1.0, rough=0.18)), coll,
                         parent=self.rail_e)
        # carriage legs, cut at ZB: steel body (x +-X_TURN) + polymer end caps (6 mm)
        for sd in (-1, 1):
            y0, y1 = sorted((sd * CAR_IN, sd * CAR_HW))
            body = C.box_minmax('car_leg%d' % sd, (-X_TURN, y0, 3.0), (X_TURN, y1, ZB), steel, coll, bevel=0.6, parent=root)
            body.data.materials.append(section)
            for p in body.data.polygons:
                if p.normal.z > 0.9:
                    p.material_index = 1
            for ex in (-1, 1):
                xa, xb = sorted((ex * X_TURN, ex * (X_TURN + 6.0)))
                cp = C.box_minmax('car_cap%d_%d' % (sd, ex), (xa, y0, 3.0), (xb, y1, ZB), cap_m, coll, bevel=0.6, parent=root)
                cp.data.materials.append(section_cap)
                for p in cp.data.polygons:
                    if p.normal.z > 0.9:
                        p.material_index = 1
            # the ball channel (race track) lying in the cut face
            ob = C._bm_object('channel%d' % sd, race_track_bm(sd, 2 * BALL_R + 0.5, ZB + 0.02), channel, coll)
            C.parent_keep(ob, root)
        # carriage flange below (mounting surface) and seal strips, so it reads as a carriage
        for sd in (-1, 1):
            y0, y1 = sorted((sd * CAR_IN, sd * CAR_HW))
            C.box_minmax('car_seal%d' % sd, (-X_TURN - 6.2, y0 + 0.3, 2.2), (X_TURN + 6.2, y1 - 0.3, 3.0), cap_m, coll, bevel=0.3, parent=root)
        # balls: two point clouds (load rows with a cyan rim, the rest plain chrome)
        sph = C.proto_sphere('rail_ball_proto', coll, subdiv=3)
        self.pc_load = C.point_cloud('balls_load', coll, sph, rim)
        self.pc_free = C.point_cloud('balls_free', coll, sph, chrome)
        for pc in (self.pc_load, self.pc_free):
            C.parent_keep(pc, root)
        self.cam = C.new_camera('Cam_rail', coll, 60)
        self.cam.data.clip_start = 0.5
        fw = 58.0 / 0.55 * S
        C.place_camera(self.cam, (0, 0, 0.9), -38, 52, fw * 60 / 36.0, 60)
        C.studio_rig(coll, (0, 0, 0.8), 5.0, k=0.42, prefix='RAIL_', rot_z=-38.0, rim_k=0.33)

    def apply(self, f):
        t = f - 38.0
        self.rail_e.location = (-V_RAIL * t, 0, 0)
        pl, rl, pf, rf = [], [], [], []
        for side in (-1, 1):
            for i in range(N_BALL):
                p, load = loop_point(i * PITCH + V_BALL * t + (0.5 * PITCH if side > 0 else 0.0), side)
                if load:
                    pl.append(tuple(p)); rl.append(BALL_R)
                else:
                    pf.append(tuple(p)); rf.append(BALL_R)
        C.set_points(self.pc_load, pl, rl)
        C.set_points(self.pc_free, pf, rf)


def build(coll, **kw):
    return RailShot(coll)
