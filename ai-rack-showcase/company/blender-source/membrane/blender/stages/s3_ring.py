"""Shot 'ring' (stage 3: phase inversion) and shot 'scale1' (stage 5, first zoom level).

A short segment of the hollow fibre seen end-on; its end face is a cut through the wall. The wall is
real sponge geometry (lib/sponge.py, 'ring' mode) with two coagulation fronts:

  stage 3: the nascent fibre is homogeneous amber dope. Water (cyan dots) reaches the wall from the
  bath (outside) and from the bore fluid (lumen); solvent (blue dots) leaves the wall. Behind each
  front the dope separates into a white, interconnected sponge: fine at the surfaces (skin on the
  lumen side), coarsest in the middle (deck SEM). The camera pushes into the wall (left = outer
  bath side, right = lumen), holds while the fronts meet, then pulls back to the white ring.

  scale1: the finished fibre end-on with two thin scale rings (outer and inner diameter) as the
  visual size cue; the camera then pushes toward the lumen skin (dissolves into 'scale2').

Molecules and pores are illustrative, not to scale (storyboard note).
"""
import math

from mathutils import Vector

from lib import common as C
from lib import sponge as S

RO, RI = 1.0, 0.6
SEG = 0.7


class RingShot(C.Shot):

    def __init__(self, coll, variant):
        super().__init__(coll)
        self.variant = variant
        growth = variant == 'ring'
        self.m = S.mat_membrane('Ring membrane ' + variant, dope=growth, fade_axis='X', fade_range=(-0.62, -0.35, 5, 6),
                                ao_dist=0.06, skin_pores=60.0 if not growth else 0.0)
        self.sp = S.sponge_object('Ring sponge ' + variant, coll, self.m, 'ring', ri=RI, ro=RO, length=SEG,
                                  voxel=0.0095, scale_fine=24.0, scale_coarse=10.5, iso_mid=0.46, iso_skin=0.70,
                                  iso_out=0.50, skin_w=0.08, out_w=0.25, seed=2.1, growth=growth, cut_rough=0.012)
        sph = C.proto_sphere('R sph ' + variant, coll)
        if growth:
            self.m_water = C.mat_particle('Water', C.C_WATER, strength=0.9)
            self.m_solv = C.mat_particle('Solvent', C.C_SOLVENT, strength=0.9)
            self.pc_w = C.point_cloud('R water', coll, sph, self.m_water)
            self.pc_s = C.point_cloud('R solvent', coll, sph, self.m_solv)
            # bore fluid in the lumen and bath around: faint tinted discs just behind the face plane
            self.m_bore = C.add_fade(C.mat_solid('Bore fluid', (0.05, 0.12, 0.55), rough=0.3, emit=(0.08, 0.2, 0.9), emit_strength=0.25), 0.35)
            bore = C.lathe('R bore', [(0.0, 0.0), (RI * 0.995, 0.0)], coll, self.m_bore, seg=96, axis='X')
            bore.location = (-0.03, 0, 0)
            self.K = [
                (32, ((0.0, 0.0, 0.0), 58.0, 14.0, 6.2, 50.0)),
                (37, ((0.0, 0.0, 0.0), 72.0, 10.0, 5.2, 50.0)),
                (45, ((0.0, -0.80, 0.02), 84.0, 4.0, 1.30, 50.0)),
                (56, ((0.0, -0.80, 0.0), 88.0, 3.0, 1.22, 50.0)),
                (64, ((-0.05, 0.0, 0.0), 64.0, 16.0, 5.6, 50.0)),
                (67, ((-0.05, 0.0, 0.0), 60.0, 17.0, 5.9, 50.0)),
            ]
        else:
            # thin scale rings at the outer and inner diameter (no characters; the page states 500 / 300 um)
            self.m_ring_o = C.mat_emit('Scale ring OD', C.ACCENT_CYAN, 2.0)
            self.m_ring_i = C.mat_emit('Scale ring ID', C.ACCENT_VIOLET, 2.0)
            C.add_fade(self.m_ring_o, 0.0)
            C.add_fade(self.m_ring_i, 0.0)
            self.rings = []
            for nm, r, m in (('OD', RO + 0.07, self.m_ring_o), ('ID', RI - 0.05, self.m_ring_i)):
                ob = C.tube_mesh('R scale ' + nm, r + 0.008, r - 0.008, 0.012, coll, m, seg=160)
                ob.location = (0.03, 0, 0)
                self.rings.append(ob)
            self.K = [
                (79, ((0.0, 0.0, 0.0), 62.0, 15.0, 6.3, 50.0)),
                (84, ((0.0, 0.0, 0.0), 70.0, 12.0, 5.6, 50.0)),
                (90, ((0.0, 0.0, 0.0), 74.0, 11.0, 5.4, 50.0)),
                # final pass: the push-in stops while the dark lumen and background still show (pass 2 went to
                # dist 1.1, the wall filled the frame edge to edge = a bright full-frame flash on the page)
                (95, ((0.0, 0.0, 0.45), 82.0, 4.0, 2.0, 50.0)),
            ]
        C.studio_rig(coll, (0, 0, 0), 0.9, k=0.33, prefix='R_', rot_z=90.0)
        self.cam = C.new_camera('R_Cam_' + variant, coll, 50)

    # ---------------------------------------------------------------- stage 3 particles
    def fronts(self, f):
        g = C.ramp(f, 39, 58)
        fl = 0.58 * g            # from the outer surface (bath)
        fr = 0.50 * C.ramp(f, 40, 57)   # from the lumen side (bore fluid)
        return fl, fr

    def particles(self, f, fl, fr):
        w_pts, w_r, s_pts, s_r = [], [], [], []
        act = C.ramp(f, 39, 43) * (1 - C.ramp(f, 57, 61))
        r_front_o = RO - fl * (RO - RI)      # radius reached by the outer front
        r_front_i = RI + fr * (RO - RI)      # radius reached by the lumen-side front
        x = 0.018
        for i in range(120):
            ang = 2 * math.pi * C.hash01(i, 1)
            ph = (C.hash01(i, 2) + f * 0.022) % 1.0
            if i % 3:      # from the bath, inward to just past the outer front
                r0, r1 = RO + 0.55 + 0.25 * C.hash01(i, 3), r_front_o - 0.03
            else:          # from the lumen centre, outward to the lumen-side front
                r0, r1 = 0.15 * C.hash01(i, 3), r_front_i + 0.03
            r = C.lerp(r0, r1, ph)
            env = C.smoothstep(ph / 0.15) * C.smoothstep((1 - ph) / 0.25) * act
            w_pts.append((x, r * math.cos(ang), r * math.sin(ang)))
            w_r.append(0.017 * env)
        for i in range(80):
            ang = 2 * math.pi * C.hash01(i, 21)
            ph = (C.hash01(i, 22) + f * 0.02) % 1.0
            if i % 2:      # leaves through the outer surface
                r0, r1 = r_front_o + 0.02, RO + 0.6
            else:          # leaves into the lumen
                r0, r1 = r_front_i - 0.02, 0.2
            r = C.lerp(r0, r1, ph)
            env = C.smoothstep(ph / 0.2) * C.smoothstep((1 - ph) / 0.3) * act * C.ramp(f, 38, 42)
            s_pts.append((x, r * math.cos(ang), r * math.sin(ang)))
            s_r.append(0.015 * env)
        C.set_points(self.pc_w, w_pts, w_r)
        C.set_points(self.pc_s, s_pts, s_r)

    def apply(self, f):
        if self.variant == 'ring':
            fl, fr = self.fronts(f)
            S.set_input(self.sp, 'front_l', fl)
            S.set_input(self.sp, 'front_r', fr)
            self.particles(f, fl, fr)
            C.set_ctrl(self.m_bore, 'CTRL_alpha', 0.6 * (1 - C.ramp(f, 57, 63)))
        else:
            a = C.ramp(f, 82, 86)
            C.set_ctrl(self.m_ring_o, 'CTRL_alpha', a * (1 - C.ramp(f, 90, 94)))
            C.set_ctrl(self.m_ring_i, 'CTRL_alpha', C.ramp(f, 84, 88) * (1 - C.ramp(f, 91, 95)))
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, variant='ring', **kw):
    return RingShot(coll, variant)
