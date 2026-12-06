"""Shots 'grind' (S4, frames 64-84) and 'metal' (80-94, key 88), 1 u = 10 cm.

grind: a bumped wafer on a black chuck table with a porous ceramic top; a rubber roller lays the
clear-cyan back-grind tape over the bump side (65.5-69.5); review 3 #1: the wafer + tape rise 1.75
(69.2-71.0), turn 180 deg about a horizontal axis along the camera's view direction (70.6-73.6, edge-on
at 72) and set down tape side down (73.2-75.0) -- timing in stages/s4_flip.py, clearance tested; the
camera breathes out while the stack is high. The grinder (white spindle fading upward, black flange,
stainless cup wheel with 28 diamond segments, axis at x +1.0) fades in after the turn while descending
(73.8-75.8 / 76.3), grinds the back from 0.08 to 0.035 (76.3-80.3) with swirl marks, a water sheen and
a sparse coolant spray; lifts 80.3-82.
metal: registered dissolve (80-84, the two cameras are identical through 84; one shared move from the
grind view to the key view 76.3-88): the same taped wafer on a black ring holder in front of a cut-away
stainless back half-shell (review 4 #4: a hard-cut sector, pale satin face, #7f848a section faces). Reveal:
shell wipe 78.0-85.9 (hard front + glint), target group descends 0.15 while fading in 82.0-86.8, plasma
84.4-87.6, mirror-silver film centre-out 84.8-88.0 (key 88); plasma out 88.3-89.0. Review 4 #1: the chamber
leaves over three rendered frames: the target group rises through a fixed hard band at the chamber top
(88.4-90.95), the shell is wiped top-down 88.7-91.0. Review 4 #2: after the key the camera holds, then follows
one handover path shared with the dice shot (registered 90-94) to the top-down dice key by 95.5.
Generic equipment shapes;
thinning and bumps exaggerated.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Quaternion, Vector

from lib import common as C
from lib import particles as PT
from stages import s4_flip as FL

TAPE_T = 0.085         # review 2 #12: tape ~2.4x the thinned wafer (0.035), cyan rim band
T0_W, T1_W = 0.08, 0.035
R_W, R_T = 1.5, 1.52
WHEEL_X = 1.0
# review 4 #1 / #2: one shared handover path for the metal camera and the dice camera (dice space = metal space
# lowered by the wafer-top difference, so both wafers project to the same ellipse on every frame 88-95.5). The
# camera holds the key view while the chamber leaves (88-90.2), then rises to the dice top-down key by 95.5
# (trapezoid, el linear in sin(el): even change of the wafer's projected height per frame). Pass 5 rose to
# el 68 over 88.6-93 (smootherstep) while the chamber left: dD 24-26 at 90 / 91.
HAND_T = (90.2, 95.5)
HAND_ACC = (0.15, 0.45)       # trap2 (acc_in, acc_out): most of the move in 91-94 (dissolve frames), a slow landing
HAND_AZ_DONE = 0.8            # the az 20 -> 0 turn ends at 80 % of the path (the die grid stops turning before 95)
DICE_KEY = (2.35, 88.0, 0.95, 0.80)   # S5 top-down key fit: ring-frame radius, el, fw, fh (stages/s5_dice.py)
BR_IN, BR_OUT, BR_Z, BR_D = (68.2, 71.0), (73.4, 78.6), 1.25, 0.36   # trapezoid eases (the return lands slowly)
CAM_M = (76.3, 88.0)     # review 3 #3: grind view -> metal key view, a slow start during the grind (both S4 shots
                         # share the path, so the 80-84 dissolve stays registered; was 83.2-88)
SWIRL_OUT = (80.3, 84.0)  # swirl-mark contrast 0.6 -> 0.2 while the camera moves (the fine arcs alias into moire at 320-400 px)
SWIRL_N, SWIRL_C = 100.0, 0.6   # review 3: 100 arcs (was 140) at 0.6 contrast: still fine marks at 1200 px, less aliasing
EL_M = 20.0             # metal key elevation (review 1 #4: a short move from the grind view, el 35)


# review 3 #3 / #4 / #7: metal reveal staggered (about one new element every 1.5 frames), exit by motion
SHELL_IN = (78.0, 85.9)      # review 4 #4: back shell bottom-up wipe (hard front + glint). It starts before the metal shot
                             # (80: 25 % up, at 7 % weight) so 84-86 change less (dL <= 14.3) and the 82 midpoint keeps
                             # the shell behind the lifting grinder flange (halo 0.041; 0.053 with the review's 80.5-85.9)
TGT_IN = (82.0, 86.8)        # target + cathode + racetrack: descend TGT_DROP -> 0 while fading in (one fade group);
                             # review 4 #4: longer and a smaller drop (the dark target arriving made dL 16-17 at 84-86)
TGT_DROP = 0.15               # pass 5: 0.5 (review 3 asked 0.8: the target's top crossed the frame top at 83-84)
PLASMA_IN = (84.4, 87.6)     # plasma sheets + plasma light + racetrack glow (pass 5: 84.8-86.8; slower on the pale shell)
FILM = (84.8, 88.0)          # silver film, centre-out, area-linear; complete at the key
PLASMA_OUT = (88.3, 89.0)    # 89: a crisp silver mirror (review 3 #7)
# review 4 #1: the chamber leaves over three rendered frames (pass 5 put the whole exit between 89 and 90: a cut).
# The target group rises through a fixed hard band at the chamber top (C.trap acc 0.25): 89 lifted a little,
# 90 mostly through, 91 gone; the shell is wiped top-down with a hard edge (89 full, 90 half, 91 gone).
TGT_OUT = (88.4, 90.95)      # trap acc 0.25: 89 lifted 0.07 (top slice in the band), 90 lifted 0.33 (about 2/3 cut), 91 gone
TGT_RISE = 0.5
SHELL_OUT = (88.7, 91.0)     # linear top-down: 89 13 % gone, 90 57 %, 91 gone
AZ_BAND, ZB0, ZB_W = 20.0, 1.8, 0.015
HOLDER_OUT = (89.0, 93.5)            # black ring holder, bottom-up holdout (pass 5: 89.5-93 smootherstep; linear and longer
HOLDER_EASE = lambda t: t          # spreads its light-page change over 90-93)
# review 4 #4: the back half-shell is a hard-cut annular sector (no soft ends / top: they read as a grey haze
# column on the light page): r 2.32-2.40, back +- SH_TH, z SH_Z0..SH_Z1; pale satin inner face, #7f848a section
# faces (ends, top, bottom) with a thin bright line along their inner edge
SH_BACK, SH_TH, SH_R0, SH_R1, SH_Z0, SH_Z1 = 106.0, 36.0, 2.32, 2.40, -0.8, 1.30   # ends at +-36 deg (+-1.41 u: behind the
# plasma sheets, inside the wafer's width); the top rim sits behind the target (a bright pale face this size costs
# dD ~21 to remove; at +-48 / 1.40 the 89-91 exit could not stay under 18 per frame)
SH_EDGE = 0.012          # wipe front band (AA-wide at 1200 px)
SH_GLINT = 0.03          # pale glint line just under the wipe front


def band_fac(nt):
    """Review 3 #4: band for the rising target group. The world-z band is evaluated where the camera
    ray meets the vertical plane through the chamber axis that faces the key camera (az 20), so every surface
    on a pixel gets the same factor: the group slides up behind a clean line (no faded cap / hollow-can look).
    1 = visible (below CTRL_band), 0 above CTRL_band + ZB_W. Review 4 #1: ZB_W is AA-wide and the band is a
    Transparent mix (not Holdout), so the shell shows where the target is cut (no hole in the shell)."""
    g = nt.nodes.new('ShaderNodeNewGeometry')
    P = C.separate(nt, g.outputs['Position'])
    I = C.separate(nt, g.outputs['Incoming'])
    nx, ny = math.sin(math.radians(AZ_BAND)), -math.cos(math.radians(AZ_BAND))
    nP = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', P['X'], nx), C.mnode(nt, 'MULTIPLY', P['Y'], ny))
    nI = C.mnode(nt, 'MAXIMUM', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', I['X'], nx), C.mnode(nt, 'MULTIPLY', I['Y'], ny)), 0.05)
    qz = C.mnode(nt, 'SUBTRACT', P['Z'], C.mnode(nt, 'MULTIPLY', I['Z'], C.mnode(nt, 'DIVIDE', nP, nI)))
    zb = C.ctrl(nt, 'CTRL_band', 99.0)
    return C.maprange(nt, qz, C.mnode(nt, 'ADD', zb, ZB_W), zb)


def wipe(nt, band=SH_EDGE):
    """Shell reveal / exit (review 4 #4): visible where world z < CTRL_wipe, an AA-wide (hard) front; Holdout
    (nothing lies behind the back shell)."""
    w = C.ctrl(nt, 'CTRL_wipe', -9.0)
    z = C.separate(nt, C.position(nt, 'WORLD'))['Z']
    return C.maprange(nt, z, C.mnode(nt, 'ADD', w, band), w, interp='LINEAR')


def shell_bm():
    """Annular sector of a vertical cylinder wall (review 4 #4): faces 0 = inner (camera side), 1 = outer, top,
    bottom and the two cut ends (the section faces)."""
    bm = bmesh.new()
    n = 96
    a0, a1 = math.radians(SH_BACK - SH_TH), math.radians(SH_BACK + SH_TH)
    V = {}
    for key, r in (('i', SH_R0), ('o', SH_R1)):
        for zk, z in (('b', SH_Z0), ('t', SH_Z1)):
            V[key, zk] = [bm.verts.new((r * math.cos(a0 + (a1 - a0) * k / n), r * math.sin(a0 + (a1 - a0) * k / n), z))
                          for k in range(n + 1)]
    ib, it, ob, ot = V['i', 'b'], V['i', 't'], V['o', 'b'], V['o', 't']
    for k in range(n):
        f = bm.faces.new((ib[k + 1], ib[k], it[k], it[k + 1]))      # inner (normal toward the axis)
        f.material_index = 0
        for q in ((ob[k], ob[k + 1], ot[k + 1], ot[k]), (it[k], ot[k], ot[k + 1], it[k + 1]), (ib[k + 1], ob[k + 1], ob[k], ib[k])):
            bm.faces.new(q).material_index = 1
    bm.faces.new((ib[0], ob[0], ot[0], it[0])).material_index = 1
    bm.faces.new((ob[n], ib[n], it[n], ot[n])).material_index = 1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


GRIND = (76.3, 80.3)    # review 3 #1: thinning after the turn and the grinder's descent (was 75-80)
GR_LIFT, GR_LIFT_END = 0.9, 82.0
GR_OUT = (99.0, 99.0)   # grinder time fade-out window (none by default)
CYAN_OFF = (72.5, 74.5)  # review 4 #8: the cyan rim light leaves the wafer while its back turns up


def wafer_t(f):
    return C.lerp(T0_W, T1_W, C.ramp(f, *GRIND))


def grind_cam(f):
    az = C.lerp(22.0, 28.0, C.lin(f, 64, 84))
    return az


# review 3 #1: the flip turns about a horizontal axis along the grind camera's view direction (world Y
# turned by the shot az at mid-turn), so frame 72 sees the wafer edge-on (no face-on disc). A half turn
# about that axis ends at an in-plane rotation GAMMA of the pre-flip orientation (R_x(pi)); the post-flip
# wafer keeps GAMMA (its back is rotationally uniform: swirl arcs, satin, film) in both S4 shots.
AZ_FLIP = grind_cam(72.0)
FLIP_AXIS = Vector((-math.sin(math.radians(AZ_FLIP)), math.cos(math.radians(AZ_FLIP)), 0.0))
Q_PRE = Quaternion((1.0, 0.0, 0.0), math.pi)
GAMMA = (Quaternion(FLIP_AXIS, math.pi) @ Q_PRE).to_euler().z


def stack_quat(f, spin_f=None):
    """Pivot orientation: pre-flip R_x(pi); turning R_axis(theta) R_x(pi); after the turn R_z(GAMMA + spin),
    the chuck spin 3 deg / frame from the end of the turn (spin_f clamps it, e.g. the metal shot)."""
    th = FL.theta(f)
    if th < math.pi - 1e-9:
        return Quaternion(FLIP_AXIS, th) @ Q_PRE
    sf = f if spin_f is None else spin_f
    return Quaternion((0.0, 0.0, 1.0), GAMMA + math.radians(3.0 * max(0.0, sf - FL.TURN[1])))


class WaferStack:
    """Tape (bottom, local z 0..TAPE_T) + wafer (back side up) under an empty pivot at the stack
    centre. Pre-flip the pivot is turned 180 deg about X (bump side up, tape on top)."""

    def __init__(self, coll, prefix, with_bumps=False):
        self.pivot = C.new_empty(prefix + ' wafer pivot', coll)
        self.pivot.rotation_mode = 'QUATERNION'
        self.m_wafer = self.mat_wafer(prefix)
        self.m_tape = C.pbr(prefix + ' BG tape', C.PAL['bgtape'], rough=0.14, transmission=0.62, coat=0.5, ior=1.45)
        tm = self.m_tape.node_tree
        # review 1 #16: opaque pale-cyan coated side band (hard switch by normal) so the tape edge reads
        o = [n for n in tm.nodes if n.type == 'OUTPUT_MATERIAL'][0]
        top = o.inputs['Surface'].links[0].from_socket
        ed = tm.nodes.new('ShaderNodeBsdfPrincipled')
        ed.inputs['Base Color'].default_value = (*C.hexlin('#b4e3ea'), 1)
        ed.inputs['Roughness'].default_value = 0.2
        ed.inputs['Coat Weight'].default_value = 0.8
        ed.inputs['Coat Roughness'].default_value = 0.06
        ed.inputs['Emission Color'].default_value = (*C.ACCENT_CYAN, 1)
        ed.inputs['Emission Strength'].default_value = 0.12
        nz = C.mnode(tm, 'ABSOLUTE', C.separate(tm, tm.nodes.new('ShaderNodeNewGeometry').outputs['Normal'])['Z'])
        smx = tm.nodes.new('ShaderNodeMixShader')
        tm.links.new(C.mnode(tm, 'LESS_THAN', nz, 0.5), smx.inputs['Fac'])
        tm.links.new(top, smx.inputs[1])
        tm.links.new(ed.outputs[0], smx.inputs[2])
        tm.links.new(smx.outputs[0], o.inputs['Surface'])
        fac = C.maprange(tm, C.separate(tm, C.position(tm, 'WORLD'))['X'], C.ctrl(tm, 'CTRL_rx', 9.0),
                         C.mnode(tm, 'SUBTRACT', C.ctrl(tm, 'CTRL_rx', 9.0), 0.03), interp='LINEAR')
        C.fade_holdout(self.m_tape, fac, ctrl_alpha=False, transparent=True)
        self.tape = C.cyl(prefix + ' tape', R_T, TAPE_T, (0, 0, TAPE_T / 2), self.m_tape, coll, seg=160)
        self.wafer = C.cyl(prefix + ' wafer', R_W, T0_W, (0, 0, 0), self.m_wafer, coll, seg=160)
        # move the wafer mesh so its origin is its bottom face (scaling z thins it from the top)
        self.wafer.data.transform(Matrix.Translation((0, 0, T0_W / 2)))
        self.wafer.location = (0, 0, TAPE_T)
        self.inner = C.new_empty(prefix + ' stack', coll)
        self.inner.parent = self.pivot
        self.inner.location = (0, 0, -(TAPE_T + T0_W) / 2)
        self.tape.parent = self.inner
        self.wafer.parent = self.inner
        self.bumps = None
        if with_bumps:
            m_b = C.pbr(prefix + ' bump', '#c9ccd0', rough=0.2, metal=1.0)
            proto = C.proto_sphere(prefix + ' bump proto', coll, None, subdiv=2)
            self.bumps = C.point_cloud(prefix + ' bumps', coll, proto, m_b)
            self.bumps.parent = self.inner
            pts, rad = [], []
            pitch = 0.055
            n = int(1.45 / pitch)
            for i in range(-n, n + 1):
                for j in range(-n, n + 1):
                    x, y = i * pitch, j * pitch
                    r = math.hypot(x, y)
                    if 1.05 < r < 1.40 and (abs(((x / 0.3) % 1) - 0.5) < 0.42) and (abs(((y / 0.3) % 1) - 0.5) < 0.42):
                        pts.append((x, y, TAPE_T - 0.004))
                        rad.append(0.016)
            C.set_points(self.bumps, pts, rad)

    def mat_wafer(self, prefix):
        """Front (bump side, local z < 0.04): silicon with die grid and bump dots. Back (local z > 0.04):
        unground grey -> ground satin silver-grey with swirl arcs (CTRL_ground), water sheen (CTRL_wet),
        sputtered mirror silver growing centre-out (CTRL_film = radius)."""
        mat = C.mat_wafer(prefix + ' wafer', pitch=0.3, die_r=1.42, bumps=1.0, bump_pitch=0.05)
        nt = mat.node_tree
        N, L = nt.nodes, nt.links
        out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
        front = out.inputs['Surface'].links[0].from_socket
        b = N.new('ShaderNodeBsdfPrincipled')
        sep = C.separate(nt, C.position(nt, 'OBJECT'))
        x, y = sep['X'], sep['Y']
        r = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', x, x), C.mnode(nt, 'MULTIPLY', y, y)))
        th = C.mnode(nt, 'ARCTAN2', y, x)
        arc = C.mnode(nt, 'ARCCOSINE', C.mnode(nt, 'MINIMUM', C.mnode(nt, 'DIVIDE', r, 2.1), 1.0))
        ph = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', th, arc), SWIRL_N / (2 * math.pi))
        sw = C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'FRACT', ph), 0.5))
        sw = C.maprange(nt, sw, 0.1, 0.5, 0.0, 1.0, interp='SMOOTHSTEP')
        g = C.ctrl(nt, 'CTRL_ground', 0.0)
        film = C.maprange(nt, r, C.mnode(nt, 'ADD', C.ctrl(nt, 'CTRL_film', 0.0), 0.04), C.ctrl(nt, 'CTRL_film', 0.0), interp='SMOOTHSTEP')
        film = C.mnode(nt, 'MULTIPLY', film, C.mnode(nt, 'GREATER_THAN', C.ctrl(nt, 'CTRL_film', 0.0), 0.001))

        def mixc(fac, a, bb):
            m = N.new('ShaderNodeMix')
            m.data_type = 'RGBA'
            L.new(fac, m.inputs['Factor'])
            for k, v in (('A', a), ('B', bb)):
                if isinstance(v, tuple):
                    m.inputs[k].default_value = (*v, 1)
                else:
                    L.new(v, m.inputs[k])
            return m.outputs['Result']
        # review 3 #3: ahead of the growing film the swirl contrast fades to the plain satin grey, so the film
        # front reads as silver spreading, not as a dark hatched disc
        fF = C.ctrl(nt, 'CTRL_film', 0.0)
        ahead = C.maprange(nt, r, C.mnode(nt, 'ADD', fF, 0.05), C.mnode(nt, 'ADD', fF, 0.6))
        ahead = C.mnode(nt, 'MAXIMUM', ahead, C.mnode(nt, 'LESS_THAN', fF, 0.001))
        sw = C.mnode(nt, 'ADD', 0.5, C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'SUBTRACT', sw, 0.5), C.mnode(nt, 'MULTIPLY', ahead, C.ctrl(nt, 'CTRL_swirl', 1.0))))
        ground_col = mixc(sw, C.hexlin('#9da1a7'), C.hexlin('#b4b8bd'))
        col = mixc(g, C.hexlin('#5b5f66'), ground_col)
        col = mixc(film, col, C.hexlin('#d8dadc'))
        L.new(col, b.inputs['Base Color'])
        # review 3 #1: the unground back is a dark dielectric-ish silicon grey (at 0.85 metallic it mirrored the
        # cyan rim light mid-flip and read as a pale glass disc); ground / filmed back stay metallic
        L.new(C.mnode(nt, 'ADD', 0.3, C.mnode(nt, 'MULTIPLY', 0.55, C.mnode(nt, 'MAXIMUM', g, film))), b.inputs['Metallic'])
        # review 3 #1: the unground back is rough (0.62) so mid-flip it reads dark silicon, not a cyan mirror
        rough = C.mnode(nt, 'ADD', 0.62, C.mnode(nt, 'MULTIPLY', g, C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'MULTIPLY', sw, 0.08), 0.36)))
        rough = C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', film, C.mnode(nt, 'SUBTRACT', 0.06, rough)), rough)   # review 2 #12: mirror
        L.new(rough, b.inputs['Roughness'])
        b.inputs['Anisotropic'].default_value = 0.3
        L.new(C.ctrl(nt, 'CTRL_wet', 0.0), b.inputs['Coat Weight'])
        b.inputs['Coat Roughness'].default_value = 0.04
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 3.0
        L.new(C.position(nt, 'OBJECT'), nz.inputs['Vector'])
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = 0.15
        L.new(nz.outputs['Fac'], bp.inputs['Height'])
        L.new(bp.outputs['Normal'], b.inputs['Coat Normal'])
        is_back = C.mnode(nt, 'GREATER_THAN', sep['Z'], T0_W / 2)
        mx = N.new('ShaderNodeMixShader')
        L.new(is_back, mx.inputs['Fac'])
        L.new(front, mx.inputs[1])
        L.new(b.outputs[0], mx.inputs[2])
        L.new(mx.outputs[0], out.inputs['Surface'])
        return mat

    def pose(self, f, z_top_support, spin_f=None):
        # review 3 #1: rise 69.8-71.0 to +1.75, turn 70.6-73.6 at height, set down 73.2-74.4 (stages/s4_flip.py;
        # lift >= 1.52 |sin theta| + 0.08 while tilted: the rim never reaches the chuck)
        h = TAPE_T + T0_W
        self.pivot.location = (0, 0, z_top_support + h / 2 + FL.lift(f))
        self.pivot.rotation_quaternion = stack_quat(f, spin_f)
        self.wafer.scale = (1, 1, wafer_t(f) / T0_W)
        g = C.ramp(f, GRIND[0], GRIND[0] + 2.0)
        C.set_ctrls(self.m_wafer, CTRL_swirl=C.lerp(SWIRL_C, 0.2, C.ramp(f, *SWIRL_OUT)), CTRL_ground=g, CTRL_wet=0.9 * C.ramp(f, GRIND[0] + 0.5, GRIND[0] + 2.0) * (1 - C.ramp(f, 81, 84)))


def handover_fits(sc, cam):
    """The metal key view (tm, dm) and the S5 top-down key (tA, dA, dice space), solved on `cam` (any 50 mm
    camera). stages/s5_dice.py solves the same fits, so both shots follow one path (review 4 #2)."""
    pts = C.cyl_pts(0, 0, 0.0, 0.1, R_T) + C.cyl_pts(0, 0, 1.2, 1.4, 1.4)
    tm, dm = C.fit_frac(sc, cam, pts, (0, 0, 0.7), 20.0, EL_M, 50.0, fw=0.58, fh=0.78)
    rr, el, fw, fh = DICE_KEY
    tA, dA = C.fit_frac(sc, cam, C.cyl_pts(0, 0, -0.1, 0.05, rr, n=24), (0, 0, 0), 0.0, el, 50.0, fw=fw, fh=fh)
    return dict(tm=tm, dm=dm, tA=tA, dA=dA)


def handover_pose(f, H):
    """Camera pose in DICE space at f >= 88 (the metal camera adds WAFER_DZ to the target's z): holds the metal
    key view, then one trapezoid move (HAND_T) to the top-down dice key; el linear in sin(el)."""
    s = C.trap2(f, *HAND_T, acc_in=HAND_ACC[0], acc_out=HAND_ACC[1])
    t0 = (H['tm'][0], H['tm'][1], H['tm'][2] - WAFER_DZ)
    el = math.degrees(math.asin(C.lerp(math.sin(math.radians(EL_M)), math.sin(math.radians(DICE_KEY[1])), s)))
    return (C.lerpv(t0, H['tA'], s), C.lerp(20.0, 0.0, min(1.0, s / HAND_AZ_DONE)), el,
            math.exp(C.lerp(math.log(H['dm']), math.log(H['dA']), s)), 50.0)


WAFER_TOP = TAPE_T + T1_W       # the metal wafer's top (on 0.085 of BG tape); the S5 wafer's top is at 0.035
WAFER_DZ = WAFER_TOP - 0.035    # 0.085: metal space = dice space + WAFER_DZ in z


class GrindShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll, variant):
        super().__init__(coll)
        self.variant = variant
        sc = bpy.context.scene
        self.stack = WaferStack(coll, 'S4' + variant[0], with_bumps=(variant == 'metal'))
        if variant == 'grind':
            self.build_grind(coll)
        else:
            self.build_metal(coll)
            # review 4 #1 / #2: the mirror back does not reflect the back strip light: during the handover rise
            # (el ~40-60) it flashed white across the whole wafer (dD 17-19 at 92-93); the key view is unchanged
            C.light_exclude(self.rig['back'], [self.stack.wafer], 'S4m_back_excl')
        self.cam = C.new_camera('S4%s_Cam' % variant, coll, 50)
        pts = C.cyl_pts(0, 0, -0.4, 0.15, 1.75)
        self.tg, self.dg = C.fit_frac(sc, self.cam, pts, (0, 0, 0.1), 25.0, 35.0, 50.0, fw=0.52, fh=0.8)
        # the metal key view (both variants: the grind camera follows the shared move 81.5-84) and the handover view
        self.H = handover_fits(sc, self.cam)
        self.tm, self.dm = self.H['tm'], self.H['dm']

    # ------------------------------------------------------------------ grind
    def build_grind(self, coll):
        self.exposure = -0.7
        anod = C.mat_anod('S4 anod')
        # review 1 #17: the black chuck body fades bottom-up during the grind -> metal dissolve (79.5-83.5)
        self.m_chuck = anod
        an = anod.node_tree
        cz = C.ctrl(an, 'CTRL_cz', -5.0)
        C.fade_holdout(anod, C.maprange(an, C.separate(an, C.position(an, 'WORLD'))['Z'], C.mnode(an, 'SUBTRACT', cz, 0.12), cz), ctrl_alpha=False)
        ss = C.mat_ss('S4 steel')
        cer = C.pbr('S4 ceramic', '#cfcbc2', rough=0.8, bump=0.25, bump_scale=160.0, bump_dist=0.003)
        C.cyl('S4 chuck', 1.75, 0.38, (0, 0, -0.2), anod, coll, seg=128, bevel=0.012)
        self.chuck_top = C.cyl('S4 porous', 1.55, 0.02, (0, 0, -0.01), cer, coll, seg=128)
        C.tube_mesh('S4 rim', 1.75, 1.55, 0.02, coll, ss, seg=128, axis='Z').location = (0, 0, -0.01)
        # laminating roller
        self.m_roller = C.fade_holdout(C.mat_rubber('S4 roller'), None, ctrl_alpha=True)
        self.m_rss = C.fade_holdout(C.mat_ss('S4 roller steel'), None, ctrl_alpha=True)
        self.m_rpw = C.fade_holdout(C.mat_powder('S4 roller bracket'), None, ctrl_alpha=True)
        self.roller = C.new_empty('S4 roller grp', coll)
        # review 1 #20: roller 3.0 long (its ends smeared on the light page)
        self.roll = C.cyl('S4 roller', 0.12, 3.0, (0, 0, 0), self.m_roller, coll, axis='Y', seg=48)
        self.roll.parent = self.roller
        C.cyl('S4 axle', 0.03, 3.36, (0, 0, 0), self.m_rss, coll, axis='Y', seg=16).parent = self.roller
        for sy in (-1, 1):
            C.box('S4 bracket', (0.12, 0.06, 0.42), (0, sy * 1.64, 0.17), self.m_rpw, coll, bevel=0.01).parent = self.roller
        # grinder: spindle column (fades upward), flange, cup wheel, 28 segments, nozzle
        self.grinder = C.new_empty('S4 grinder', coll)
        self.m_col = C.mat_powder('S4 spindle')
        fac = C.soft_mask(self.m_col.node_tree, 'axis', 'OBJECT', axis='Z', d0=0.55, d1=1.25)
        C.fade_holdout(self.m_col, fac, ctrl_alpha=True)
        col = C.cyl('S4 spindle', 0.55, 1.6, (0, 0, 0.8), self.m_col, coll, seg=64)
        col.data.transform(Matrix.Translation((0, 0, 0)))
        col.location = (0, 0, 0.0)
        col.data.transform(Matrix.Translation((0, 0, 0.8)))
        col.location = (0, 0, 0.42)
        col.parent = self.grinder
        self.m_fl = C.fade_holdout(C.mat_anod('S4 flange'), None, ctrl_alpha=True)
        self.m_cup = C.fade_holdout(C.mat_ss('S4 cup', rough=0.18), None, ctrl_alpha=True)
        self.m_seg = C.fade_holdout(C.pbr('S4 diamond seg', '#4a4c50', rough=0.6, metal=0.4, bump=0.6, bump_scale=300.0, bump_dist=0.004), None, ctrl_alpha=True)
        self.wheel = C.new_empty('S4 wheel', coll)
        self.wheel.parent = self.grinder
        C.cyl('S4 flange', 0.75, 0.14, (0, 0, 0.35), self.m_fl, coll, seg=96, bevel=0.01).parent = self.wheel
        cup = C.lathe('S4 cup', [(0.25, 0.28), (1.05, 0.28), (1.05, 0.08), (0.92, 0.08), (0.92, 0.2), (0.25, 0.2)],
                      coll, self.m_cup, seg=128, closed=True, sharp=35)
        cup.parent = self.wheel
        bm = bmesh.new()
        for k in range(28):
            a = 2 * math.pi * k / 28
            seg = bmesh.ops.create_cube(bm, size=1.0)['verts']
            for v in seg:
                v.co = Vector((v.co.x * 0.08, v.co.y * 0.2, v.co.z * 0.08))
                v.co = Matrix.Rotation(a, 3, 'Z') @ (v.co + Vector((0.985, 0, 0.04)))
        sg = C.mesh_object('S4 segments', bm, coll, self.m_seg, smooth=False)
        sg.parent = self.wheel
        self.grinder.location = (WHEEL_X, 0, 2.0)
        # coolant nozzle (stainless pipe) + droplet streaks
        self.m_noz = C.fade_holdout(C.mat_ss('S4 nozzle'), None, ctrl_alpha=True)
        npts = [Vector((-1.25, -1.35, 0.95)), Vector((-0.9, -1.0, 0.6)), Vector((-0.55, -0.65, 0.32))]
        self.noz_tip = npts[-1]
        self.nozzle, _ = C.sweep_tube('S4 nozzle', coll, npts, 0.03, self.m_noz, seg=12, n_per=8)
        self.m_drop = PT.mat_streak('S4 coolant', C.hexlin(C.PAL['cool']), 3.0, body=(0.55, 0.75, 0.8))
        self.drops = PT.streak_object('S4 drops', self.m_drop, coll)
        # lights + contact shadow
        self.rig = C.studio_rig(coll, (0, 0, 0.2), 1.8, k=0.4, prefix='S4_')
        fl = C.shadow_floor(coll, -0.4, size=40, name='S4_floor')
        C.contact_shadow(coll, fl, (0, 0, 0), height=4.5, spot_w=1100.0, lift_w=4400.0, cone=70, soft=0.8)
        # review 4 #8: over 72.5-74.5 the cyan rim light leaves the wafer (its unground back read pale cyan, as pale as
        # the tape face, at 73; tests/r6 showed the cyan rim, not the key / top strip, is the cause; it changes the
        # wafer by < 1 grey level at 74-76, so the switch does not show)
        self.cyan_rc0 = self.rig['cyan'].light_linking.receiver_collection
        self.cyan_rc_flip = C.light_exclude(self.rig['cyan'], [self.stack.wafer], 'S4_cyan_flip_excl')
        self.rig['cyan'].light_linking.receiver_collection = self.cyan_rc0

    def grind_pose(self, f):
        st = self.stack
        st.pose(f, 0.0)
        self.rig['cyan'].light_linking.receiver_collection = self.cyan_rc_flip if CYAN_OFF[0] <= f <= CYAN_OFF[1] else self.cyan_rc0
        # tape appears behind the roller (66-70); the roller lifts and fades 70-71.5
        rx = C.lerp(-1.9, 1.9, C.ramp(f, 65.5, 69.5))     # review 3: half a frame earlier (its fastest crossing hit 69)
        C.set_ctrl(st.m_tape, 'CTRL_rx', rx if f < 70.5 else 9.0)
        # (every value is set for every frame: no state may carry over from an earlier frame)
        ztop = T0_W + TAPE_T
        self.roller.location = (rx, 0, ztop + 0.12 + 0.5 * C.ramp(f, 69.5, 71.0))
        self.roll.rotation_euler = (0, rx / 0.12, 0)
        a = 1 - C.ramp(f, 69.5, 71.0)
        for m in (self.m_roller, self.m_rss, self.m_rpw):
            C.set_ctrl(m, 'CTRL_alpha', a)
        for ob in [self.roller] + list(self.roller.children_recursive):
            ob.hide_render = a <= 0.001
        # grinder: review 3 #1: only after the turn: fades in 73.8-75.8 (linear, even steps) while descending
        # 73.8-76.3, grinds 76.3-80.3 following the thinning top, lifts 80.3-82
        top = TAPE_T + wafer_t(f)
        z = top + 1.2 * (1 - C.ramp(f, 73.8, GRIND[0])) + GR_LIFT * C.ramp(f, GRIND[1], GR_LIFT_END)
        self.grinder.location = (WHEEL_X, 0, z)
        self.wheel.rotation_euler = (0, 0, math.radians(6.0 * f))
        a = C.lin(f, 73.8, 75.8) * (1 - C.lin(f, *GR_OUT))
        for m in (self.m_col, self.m_fl, self.m_cup, self.m_seg, self.m_noz):
            C.set_ctrl(m, 'CTRL_alpha', a)
        for ob in [self.grinder, self.nozzle] + list(self.grinder.children_recursive):
            ob.hide_render = a <= 0.001
        # review 3: done by 82.5 (with the camera lower at the 82 midpoint the black side band read as a halo)
        C.set_ctrl(self.m_chuck, 'CTRL_cz', C.lerp(-0.7, -0.03, C.smootherstep(C.lin(f, 79.5, 82.5))))
        # coolant: <= 40 droplet streaks from the nozzle into the contact zone, 75.8-81.3
        on = C.ramp(f, 75.8, 77.8) * (1 - C.ramp(f, GRIND[1], GRIND[1] + 1.0))
        C.set_ctrl(self.m_drop, 'CTRL_level', on)
        st_ = []
        if on > 0:
            for i in range(36):
                T = 1.6 + 0.8 * C.hash01(i, 1)
                age = PT.life(f, 75.3, T, T * C.hash01(i, 2))
                if age is None:
                    continue
                e = PT.envelope(age, 0.15, 0.2)
                tgt = Vector((-0.05 + 0.25 * (C.hash01(i, 3) - 0.5), -0.15 + 0.4 * (C.hash01(i, 4) - 0.5), top + 0.01))
                p0 = self.noz_tip + Vector((0.02, 0.02, -0.02))
                d = tgt - p0
                p = p0 + d * age + Vector((0, 0, -0.08 * age * (1 - age)))
                st_.append((p, d.normalized(), 0.09 * e, 0.007 * e))
        PT.write_streaks(self.drops, st_)

    # ------------------------------------------------------------------ metal
    def build_metal(self, coll):
        self.exposure = -0.6
        anod = C.mat_anod('S4m anod')
        # review 1 #17: the black ring holder fades bottom-up during the metal -> dice dissolve (89.5-93)
        self.m_holder = anod
        an = anod.node_tree
        cz = C.ctrl(an, 'CTRL_cz', -5.0)
        C.fade_holdout(anod, C.maprange(an, C.separate(an, C.position(an, 'WORLD'))['Z'], C.mnode(an, 'SUBTRACT', cz, 0.06), cz), ctrl_alpha=False)
        C.tube_mesh('S4m ring holder', 1.60, 1.30, 0.12, coll, anod, seg=128, axis='Z').location = (0, 0, -0.06)
        # chamber: back half-shell. Review 4 #4: a hard-cut steel half-shell (pass 5 faded its ends, top and bottom
        # and wiped it with a 0.3 soft band: on #f3f5f9 its mid-grey face read as a haze column). Pale satin inner
        # face (straight luma >= 185), #7f848a section faces with a thin bright line along their inner edge, a hard
        # wipe front with a pale glint line just under it.
        m_ch = C.pbr('S4m chamber', '#eef1f4', rough=0.42, metal=0.15, aniso=0.3, spec=0.4)
        p_ch = C.principled(m_ch.node_tree)
        p_ch.inputs['Emission Color'].default_value = (*C.hexlin('#f2f5f8'), 1)
        p_ch.inputs['Emission Strength'].default_value = 0.10
        m_sec = C.pbr('S4m section', '#7f848a', rough=0.45, metal=0.3)
        nt = m_sec.node_tree
        sep = C.separate(nt, C.position(nt, 'WORLD'))
        r = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', sep['X'], sep['X']), C.mnode(nt, 'MULTIPLY', sep['Y'], sep['Y'])))
        line = C.mnode(nt, 'LESS_THAN', r, SH_R0 + 0.016)                       # bright edge line along the inner edge
        ps = C.principled(nt)
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(line, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin('#7f848a'), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#f4f6f8'), 1)
        nt.links.new(mx.outputs['Result'], ps.inputs['Base Color'])
        ps.inputs['Emission Color'].default_value = (1.0, 1.0, 1.0, 1)
        nt.links.new(C.mnode(nt, 'MULTIPLY', line, 0.6), ps.inputs['Emission Strength'])
        for m in (m_ch, m_sec):
            nt = m.node_tree
            # glint: a pale emissive line just under the wipe front (only while the front is inside the shell)
            z = C.separate(nt, C.position(nt, 'WORLD'))['Z']
            w = C.ctrl(nt, 'CTRL_wipe', -9.0)
            gl = C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'GREATER_THAN', z, C.mnode(nt, 'SUBTRACT', w, SH_GLINT)), C.ctrl(nt, 'CTRL_glint', 0.0))
            out = [n for n in nt.nodes if n.type == 'OUTPUT_MATERIAL'][0]
            src = out.inputs['Surface'].links[0].from_socket
            em = nt.nodes.new('ShaderNodeEmission')
            em.inputs['Color'].default_value = (*C.hexlin('#f6f8fb'), 1)
            em.inputs['Strength'].default_value = 1.6
            gm = nt.nodes.new('ShaderNodeMixShader')
            nt.links.new(gl, gm.inputs['Fac'])
            nt.links.new(src, gm.inputs[1])
            nt.links.new(em.outputs[0], gm.inputs[2])
            nt.links.new(gm.outputs[0], out.inputs['Surface'])
            C.fade_holdout(m, wipe(nt), ctrl_alpha=False)
        self.shell_mats = [m_ch, m_sec]
        self.chamber_mats = []
        sh = C.mesh_object('S4m shell', shell_bm(), coll, m_ch, smooth=True, sharp_angle=40)
        sh.data.materials.append(m_sec)
        # review 2 #12 / #8: the half-shell stays as the opaque carrier of the plasma glow (an emission +
        # transparent sheet over nothing is lost in the transparent film); it is wiped away top-down
        # (SHELL_OUT) with the target, so the 92 handover is only the wafer on its tape and holder
        # target with a violet racetrack ring on its underside, cathode block above (fades up)
        self.z_gap0 = TAPE_T + T1_W
        zt = self.z_gap0 + 1.2
        m_tgt = C.pbr('S4m target', '#6d7178', rough=0.35, metal=1.0)
        C.fade_holdout(m_tgt, None, ctrl_alpha=True)     # time fade = deterministic fade parts (render_seq)
        self.chamber_mats.append(m_tgt)
        self.tgt_group = C.new_empty('S4m target group', coll)
        C.cyl('S4m target', 1.4, 0.12, (0, 0, zt + 0.06), m_tgt, coll, seg=128, bevel=0.01).parent = self.tgt_group
        # review 1 #16: a short stainless cathode housing, closed and fully inside the frame
        m_cat = C.mat_ss('S4m cathode', rough=0.26)
        C.fade_holdout(m_cat, None, ctrl_alpha=True)     # closed top, no fade band (a faded cap read as a hole)
        self.chamber_mats.append(m_cat)
        C.cyl('S4m cathode', 1.2, 0.22, (0, 0, zt + 0.12 + 0.11), m_cat, coll, seg=96, bevel=0.012).parent = self.tgt_group
        self.m_race = C.pbr('S4m racetrack', '#b9a6ff', rough=0.4, emit=C.PAL['uv'], emit_strength=0.0)
        C.fade_holdout(self.m_race, None, ctrl_alpha=True)
        self.chamber_mats.append(self.m_race)
        rt = C.tube_mesh('S4m racetrack', 1.0, 0.72, 0.012, coll, self.m_race, seg=128, axis='Z')
        rt.location = (0, 0, zt - 0.006)
        rt.parent = self.tgt_group
        C.glow_only(rt)
        rt.visible_glossy = True
        # plasma: 5 soft sheets facing the camera, stacked in depth
        def sheet_mask(nt):
            # review 1 #16: soft-cornered (p 4) sheets bounded inside the shell, no vertical smears
            m = C.soft_mask(nt, 'superellipse', 'OBJECT', plane='XZ', center=(0, 0), ax=1.15, ay=0.5, p=4.0, d0=0.25)
            # review 2 #12: lower emission near the wafer, so its back reads mirror silver, not lavender
            z = C.separate(nt, C.position(nt, 'OBJECT'))['Z']
            return C.mnode(nt, 'MULTIPLY', m, C.maprange(nt, z, -0.5, -0.05, 0.15, 1.0))
        self.m_glow = C.mat_glow('S4m plasma', C.PAL['uv'], strength=0.5, mask=sheet_mask)
        self.sheets = []
        for k in range(5):
            bm = bmesh.new()
            v = [bm.verts.new(p) for p in ((-1.4, 0, -0.65), (1.4, 0, -0.65), (1.4, 0, 0.65), (-1.4, 0, 0.65))]
            bm.faces.new(v)
            ob = C.mesh_object('S4m sheet%d' % k, bm, coll, self.m_glow, smooth=False)
            a = math.radians(16.0)
            dy = -0.9 + 1.8 * k / 4
            ob.location = (-math.sin(a) * dy * -1 * 0 + math.sin(a) * dy, -math.cos(a) * dy * -1, self.z_gap0 + 0.6)
            ob.location = (math.sin(a) * -dy * -1, math.cos(a) * dy, self.z_gap0 + 0.6)
            ob.rotation_euler = (0, 0, a)
            C.no_shadow(ob)
            ob.visible_diffuse = False
            ob.visible_glossy = False        # review 2 #12: the mirror back must not reflect a lavender haze
            self.sheets.append(ob)
        # silver atom streaks
        # review 1 #19: fewer, thinner, shorter silver-grey streaks, inside the target-wafer gap only
        self.m_atom = PT.mat_streak('S4m atoms', (0.62, 0.64, 0.68), 1.3, core=(0.86, 0.87, 0.9), body=(0.45, 0.47, 0.5))
        self.atoms = PT.streak_object('S4m atoms', self.m_atom, coll)
        self.zt = zt
        for m in self.chamber_mats:
            C.fade_holdout(m, band_fac(m.node_tree), ctrl_alpha=False, transparent=True)
        # violet light from the plasma onto the wafer, ring and wall (opaque carrier on the light page)
        self.plasma_light = C.area_light('S4m plasma light', coll, (0, 0, zt - 0.15), (0, 0, 0), 2.2, 2.2, 0.0, C.hexlin(C.PAL['uv']), spread=150)
        self.plasma_light.parent = self.tgt_group
        self.plasma_light.visible_glossy = False
        self.rig = C.studio_rig(coll, (0, 0, 0.6), 2.2, k=0.36, prefix='S4m_')

    def metal_pose(self, f):
        st = self.stack
        st.pose(max(f, 82.0), 0.0, spin_f=min(f, 84.0))
        # staggered reveal (timings at the top of the module): back shell bottom-up wipe SHELL_IN; target +
        # cathode + racetrack descend TGT_DROP while fading in TGT_IN (one fade group); plasma PLASMA_IN; silver
        # film FILM centre-out (area-linear); atoms with the film. Exit (review 4 #1): plasma out PLASMA_OUT; the
        # target group rises TGT_RISE through the fixed hard band (TGT_OUT, no time fade); shell wiped top-down
        # (SHELL_OUT): the chamber leaves over 89, 90 and 91.
        ta = C.lin(f, *TGT_IN)
        for m in self.chamber_mats:
            C.set_ctrl(m, 'CTRL_alpha', ta)
            C.set_ctrl(m, 'CTRL_band', ZB0 if f >= TGT_OUT[0] - 0.1 else 99.0)
        rise = TGT_RISE * C.trap(f, *TGT_OUT, acc=0.25)
        self.tgt_group.location = (0, 0, TGT_DROP * (1 - C.trap(f, *TGT_IN, acc=0.3)) + rise)
        gone = f >= TGT_OUT[1]
        for ob in [self.tgt_group] + list(self.tgt_group.children):
            if ob.type != 'LIGHT':
                ob.hide_render = ta <= 0.001 or gone
        # review 4 #4 / #1: one hard front (+ glint) bottom-up 80.5-85.9 and top-down 89.0-90.9 (linear)
        lo, hi = SH_Z0 - SH_EDGE - 0.005, SH_Z1 + 0.005
        if f < SHELL_IN[0]:
            ws = -9.0
        elif f <= SHELL_OUT[0]:
            ws = C.lerp(lo, hi, C.lin(f, *SHELL_IN))
        else:
            ws = C.lerp(hi, lo, C.lin(f, *SHELL_OUT))
        glint = 1.0 if lo + 0.05 < ws < hi - 0.01 else 0.0
        for m in self.shell_mats:
            C.set_ctrls(m, CTRL_wipe=ws, CTRL_glint=glint)
        dim = 1 - C.lin(f, *PLASMA_OUT)
        lvl = C.lin(f, *PLASMA_IN) * dim
        C.set_ctrl(self.m_race, 'CTRL_emit', 6.0 * lvl)
        C.set_ctrl(self.m_glow, 'CTRL_level', lvl)
        for ob in self.sheets:
            ob.hide_render = lvl <= 0.001
        self.plasma_light.data.energy = 70.0 * lvl
        film = 1.62 * math.sqrt(C.lin(f, *FILM))     # area grows evenly; r 1.54 (complete) at the key
        C.set_ctrl(st.m_wafer, 'CTRL_film', film)
        C.set_ctrl(self.m_holder, 'CTRL_cz', C.lerp(-0.3, 0.0, HOLDER_EASE(C.lin(f, *HOLDER_OUT))))
        C.set_ctrl(st.m_wafer, 'CTRL_ground', 1.0)
        C.set_ctrl(st.m_wafer, 'CTRL_wet', 0.0)
        alvl = C.ramp(f, FILM[0], FILM[0] + 0.7) * dim
        C.set_ctrl(self.m_atom, 'CTRL_level', alvl)
        ss = []
        if alvl > 0:
            for i in range(28):
                T = 2.2 + 1.2 * C.hash01(i, 11)
                age = PT.life(f, 83.0, T, T * C.hash01(i, 12))
                if age is None:
                    continue
                a = 2 * math.pi * C.hash01(i, 13)
                r0 = 0.72 + 0.22 * C.hash01(i, 14)
                p0 = Vector((r0 * math.cos(a), r0 * math.sin(a), self.zt - 0.06))
                r1 = 0.95 * math.sqrt(C.hash01(i, 15))
                a1 = 2 * math.pi * C.hash01(i, 16)
                p1 = Vector((r1 * math.cos(a1), r1 * math.sin(a1), self.z_gap0 + 0.08))
                e = PT.envelope(age, 0.15, 0.15)
                d = p1 - p0
                ss.append((p0 + d * age, d.normalized(), 0.075 * e, 0.0042 * e))
        PT.write_streaks(self.atoms, ss)

    def camera(self, f):
        # breathe out while the wafer flips high (review 3 #1: re-fitted to the 1.75 lift and the later
        # set-down; the raised, turning stack stays inside y 0.15-0.85)
        br = C.trap(f, *BR_IN, acc=0.3) - C.trap2(f, *BR_OUT, acc_in=0.2, acc_out=0.5)
        tg = (self.tg[0], self.tg[1], self.tg[2] + BR_Z * br)
        g = (tg, grind_cam(f), 35.0, self.dg * (1 + BR_D * br), 50.0)
        if f <= CAM_M[0]:
            return g
        # review 3 #3: one move from the grind view to the metal key view, 76.3-88.0 (trapezoid, slow start during
        # the grind), shared by both S4 shots (identical cameras through 84: the 80-84 dissolve stays registered).
        # The same path as before over 11.7 frames instead of 4.8: at 83.2-88 the camera alone made dD 20-22
        m = (self.tm, 20.0, EL_M, self.dm, 50.0)
        if f <= 88.0:
            # asymmetric: most of the travel while only the grind / dissolve change (77-82), a slow landing while
            # the chamber, target, plasma and film arrive (83-88)
            t = C.trap2(f, *CAM_M, acc_in=0.15, acc_out=0.45)
            tt = C.trap2(f, CAM_M[0], CAM_M[1] - 0.8, acc_in=0.15, acc_out=0.45)      # the aim leads a little
            return (C.lerpv(g[0], m[0], tt), C.lerp(g[1], m[1], t), C.lerp(g[2], m[2], t),
                    math.exp(C.lerp(math.log(g[3]), math.log(m[3]), t)), 50.0)
        # review 4 #1 / #2: after the key the camera holds while the chamber leaves, then follows the shared handover
        # path to the dice top-down key (the dice camera follows the same path: registered 90-94)
        tg, az, el, d, lens = handover_pose(f, self.H)
        return ((tg[0], tg[1], tg[2] + WAFER_DZ), az, el, d, lens)

    def reg_points(self, f):
        """qa REG (review 4 #9): the registered part, the wafer (rim, bottom and top) in world space."""
        t = wafer_t(f) if self.variant == 'grind' else T1_W
        return C.cyl_pts(0, 0, TAPE_T, TAPE_T + t, R_W, n=48)

    def apply(self, f):
        if self.variant == 'grind':
            self.grind_pose(f)
        else:
            self.metal_pose(f)
        tgt, az, el, dist, lens = self.camera(f)
        C.place_camera(self.cam, tgt, az, el, dist, lens)


def build(coll, variant='grind', **kw):
    return GrindShot(coll, variant)
