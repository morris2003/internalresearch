"""Shot 'tff' - stage 8 close-up: one hollow fibre cut open lengthwise, tangential flow.

The front half of one fibre is removed (cut face toward the camera). Its wall is real sponge
geometry (lib/sponge.py): dense skin with small round pores on the lumen side, the largest pores in
the middle, finer toward the outer surface. Neighbouring fibres of the bundle sit behind.

Flow (all positions are functions of the frame number):
  feed = violet large particles + cyan small particles entering from the left along the lumen;
  large particles (retained, e.g. EVs) stay in the lumen; a few roll slowly along the skin
  (polarisation layer) and are carried on downstream as retentate (right);
  small particles turn toward the wall, cross it in the cut face and leave on the shell side as
  permeate, drifting downstream outside the fibre.
Proportions: OD 500 um, ID 300 um (Qflow custom series brochure) -> ri/ro = 0.6.
"""
import math

import bpy
from mathutils import Vector

from lib import common as C
from lib import sponge as S

RO, RI = 1.0, 0.6
LEN = 7.4
FADE = (-3.5, -2.55, 2.55, 3.5)     # soft alpha fade of the fibre ends along X
F0, F1 = 156, 175


class TffShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        self.m_wall = S.mat_membrane('TFF membrane', fade_axis='X', fade_range=FADE, ao_dist=0.10, skin_pores=26.0)
        self.fibre = S.sponge_object('TFF fibre', coll, self.m_wall, 'halftube', ri=RI, ro=RO, length=LEN,
                                     voxel=0.0135, scale_fine=15.0, scale_coarse=6.5, iso_mid=0.455,
                                     iso_skin=0.75, iso_out=0.49, skin_w=0.09, out_w=0.2, seed=1.3)
        # particles
        self.m_big = C.mat_particle('Retained', C.C_FEED, strength=0.45)
        self.m_small = C.mat_particle('Permeate small', C.C_PERMEATE, strength=0.8)
        sph = C.proto_sphere('TFF sph', coll)
        cap = C.proto_capsule('TFF cap', coll)
        self.pc_big = C.point_cloud('TFF big', coll, sph, self.m_big)
        self.pc_small = C.point_cloud('TFF small', coll, cap, self.m_small)
        # lights
        C.studio_rig(coll, (0, 0.6, 0), 1.25, k=0.42, prefix='T_')
        self.cam = C.new_camera('T_Cam', coll, 50)
        self.cam.data.dof.use_dof = True
        self.cam.data.dof.aperture_fstop = 6.0
        self.K = [
            (F0, ((-0.5, 0.5, -0.15), -26.0, 20.0, 14.5, 50.0)),
            (161, ((-0.3, 0.35, -0.18), -28.0, 18.0, 9.6, 50.0)),
            (170, ((0.3, 0.35, -0.16), -21.0, 15.0, 9.1, 50.0)),
            (F1, ((0.4, 0.5, -0.15), -14.0, 16.0, 13.5, 50.0)),
        ]

    @staticmethod
    def end_fade(x, a=2.35, b=3.2):
        return C.smoothstep((b - abs(x)) / (b - a))

    def particles(self, f):
        big, rb = [], []
        span = 6.6
        # retained: in the lumen, moving downstream; speed profile: faster on the axis (laminar)
        for i in range(46):
            a = 2 * math.pi * C.hash01(i, 1)
            rr = (RI - 0.12) * math.sqrt(C.hash01(i, 2))
            v = 0.055 * (1.0 - 0.55 * (rr / RI) ** 2)
            x = -span / 2 + ((C.hash01(i, 3) + v * f / span * 6.0) % 1.0) * span
            y, z = rr * math.cos(a), rr * math.sin(a)
            if y < -0.45:
                y = -0.45
            wob = 0.03 * math.sin(f * 0.21 + 6.0 * C.hash01(i, 4))
            big.append((x, y, z + wob))
            rb.append((0.075 + 0.03 * C.hash01(i, 5)) * self.end_fade(x))
        # polarisation layer: a few retained particles roll slowly along the skin (back half, visible)
        for i in range(16):
            a = math.radians(-60 + 120 * C.hash01(i, 61))        # around the back of the lumen
            x = -span / 2 + ((C.hash01(i, 62) + 0.018 * f / span * 6.0) % 1.0) * span
            r = RI - 0.085
            big.append((x, r * math.cos(a), r * math.sin(a)))
            rb.append(0.078 * self.end_fade(x))
        C.set_points(self.pc_big, big, rb)

        sm, rs, rot, scl = [], [], [], []
        for i in range(52):
            ph = (C.hash01(i, 11) + f * 0.012) % 1.0
            side = 1.0 if C.hash01(i, 12) < 0.5 else -1.0        # crosses the upper or lower cut face
            x0 = -3.1 + 4.4 * C.hash01(i, 13)
            a0 = 2 * math.pi * C.hash01(i, 14)
            r0 = 0.45 * math.sqrt(C.hash01(i, 15))
            p0 = Vector((x0, r0 * math.cos(a0), r0 * math.sin(a0)))
            if p0.y < -0.4:
                p0.y = -0.4
            pw = Vector((x0 + 1.15, -0.012, side * RI))           # enters the wall at the cut face
            pe = Vector((x0 + 1.35, -0.012, side * RO))           # leaves the outer surface
            po = Vector((x0 + 2.25, -0.03, side * (RO + 0.42)))   # drifts downstream on the shell side
            if ph < 0.42:
                t = C.smoothstep(ph / 0.42)
                p = p0.lerp(pw, t)
                p.x = C.lerp(x0, pw.x, ph / 0.42)
                d = (pw - p0)
            elif ph < 0.72:
                t = (ph - 0.42) / 0.30
                p = pw.lerp(pe, t)
                d = (pe - pw)
            else:
                t = (ph - 0.72) / 0.28
                p = pe.lerp(po, C.smoothstep(t))
                d = (po - pe)
            env = C.smoothstep(ph / 0.08) * C.smoothstep((1.0 - ph) / 0.12) * self.end_fade(p.x, 2.2, 3.0)
            inwall = 0.42 <= ph < 0.72
            sm.append(tuple(p))
            rs.append(0.04 * env * (0.85 if inwall else 1.0))
            rot.append(C.streak_rot(d))
            scl.append((1.9 if not inwall else 1.4, 1, 1))
        C.set_points(self.pc_small, sm, rs, rot, scl)

    def apply(self, f):
        self.particles(f)
        st = C.cam_keys_apply(self.cam, f, self.K)
        self.cam.data.dof.focus_distance = st[3] * 0.97


def build(coll, glb=None, **kw):
    return TffShot(coll)
