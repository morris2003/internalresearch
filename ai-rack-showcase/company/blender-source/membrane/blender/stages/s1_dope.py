"""Shot 'dope' - stage 1: dope preparation (generic practice; recipe and conditions are not public).

Two stainless mixing tanks (as on the company's line drawing). The front one is cut away: amber dope
inside, a pitched-blade impeller turning on its shaft, white PES granules dropping in and
dissolving (shrinking) while the liquid clears from cloudy to clear amber, small bubbles rising and
vanishing (degassing). At the end the dope leaves through the bottom valve: an amber line that
pulses along the outlet pipe toward the metering pump (off frame, faded).
"""
import math

import bpy
from mathutils import Vector

from lib import common as C

R_T, H_T = 0.9, 1.3          # tank inner radius / height (bottom of the cylinder at z=0)
FLOOR_Z = -0.95
LIQ = 0.95                   # liquid level


def mat_dope_liquid():
    """Amber dope: cloudy (CTRL_cloud 1) -> clear translucent amber (0)."""
    mat = bpy.data.materials.new('Dope liquid')
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    clear = N.new('ShaderNodeBsdfPrincipled')
    clear.inputs['Base Color'].default_value = (0.85, 0.40, 0.06, 1)
    clear.inputs['Roughness'].default_value = 0.08
    clear.inputs['Transmission Weight'].default_value = 0.55
    clear.inputs['Coat Weight'].default_value = 0.5
    cloudy = N.new('ShaderNodeBsdfPrincipled')
    cloudy.inputs['Base Color'].default_value = (0.82, 0.62, 0.40, 1)
    cloudy.inputs['Roughness'].default_value = 0.4
    cloudy.inputs['Subsurface Weight'].default_value = 0.6
    cloudy.inputs['Subsurface Radius'].default_value = (1.0, 0.8, 0.6)
    cloudy.inputs['Subsurface Scale'].default_value = 0.05
    k = C.control_value(nt, 'CTRL_cloud', 1.0)
    mx = N.new('ShaderNodeMixShader')
    L.new(k.outputs[0], mx.inputs['Fac'])
    L.new(clear.outputs[0], mx.inputs[1])
    L.new(cloudy.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


class DopeShot(C.Shot):
    exposure = 0.1

    def __init__(self, coll):
        super().__init__(coll)
        steel = C.mat_steel('Tank steel', tint=(0.86, 0.87, 0.88), rough=0.3, aniso=0.5)
        steel_in = C.mat_solid('Tank inside', (0.55, 0.56, 0.58), rough=0.3, metal=1.0)
        dark = C.mat_solid('Motor housing', (0.08, 0.085, 0.09), rough=0.35, coat=0.3)
        self.m_liq = mat_dope_liquid()
        cut = dict(a0=math.radians(-45), a1=math.radians(225), closed=True, seg=96)   # front 90 deg open
        # tank shell: cylinder + dished bottom, wall thickness 0.04 (closed profile)
        t = 0.04
        shell = [(R_T, H_T), (R_T, 0.0)] + [(R_T * math.cos(a), -0.32 * math.sin(a)) for a in
                                             [math.radians(x) for x in (15, 35, 55, 75, 90)]]
        inner = [(r, z) for r, z in shell]
        outer = [(r + t, z) if i < 2 else (r * (1 + t / R_T), z - t) for i, (r, z) in enumerate(shell)]
        prof = outer + list(reversed(inner))
        prof = [(max(r, 0.0), z) for r, z in prof]
        self.tank = C.lathe('D tank', prof, coll, steel, **cut)
        # lid (full) and motor
        C.lathe('D lid', [(0.0, H_T + 0.06), (R_T + 0.08, H_T + 0.06), (R_T + 0.08, H_T), (0.0, H_T)], coll, steel,
                seg=96, closed=True)
        C.lathe('D motor', [(0.0, H_T + 0.06), (0.22, H_T + 0.06), (0.22, H_T + 0.62), (0.16, H_T + 0.7), (0.0, H_T + 0.7)],
                coll, dark, seg=64, closed=True)
        # legs
        for k in range(3):
            a = math.radians(90 + 120 * k)
            leg = C.tube_mesh('D leg%d' % k, 0.045, 0.0, 0.75, coll, steel, seg=20, axis='Z')
            leg.location = ((R_T - 0.05) * math.cos(a), (R_T - 0.05) * math.sin(a), -0.32 - 0.25)
        # liquid (same cut), with a shallow vortex dip at the shaft
        liq = [(0.0, LIQ - 0.06), (0.25, LIQ - 0.02), (R_T - 0.003, LIQ), (R_T - 0.003, 0.0)] + \
              [((R_T - 0.003) * math.cos(math.radians(x)), -0.30 * math.sin(math.radians(x))) for x in (20, 45, 70, 90)]
        liq = [(max(r, 0.0), z) for r, z in liq]
        C.lathe('D liquid', liq, coll, self.m_liq, **cut)
        # shaft + impeller (rotates)
        self.imp = C.new_empty('D impeller', coll)
        sh = C.tube_mesh('D shaft', 0.035, 0.0, H_T + 0.1, coll, steel, seg=24, axis='Z')
        sh.location = (0, 0, (H_T + 0.1) / 2 + 0.12)
        hub = C.tube_mesh('D hub', 0.07, 0.0, 0.08, coll, steel, seg=24, axis='Z')
        hub.parent = self.imp
        hub.location = (0, 0, 0.2)
        import bmesh
        for k in range(4):
            bm = bmesh.new()
            bmesh.ops.create_cube(bm, size=1.0)
            blade = C.mesh_object('D blade%d' % k, bm, coll, steel, smooth=False)
            blade.scale = (0.34, 0.11, 0.012)
            blade.rotation_euler = (math.radians(40), 0, math.radians(90 * k))
            ang = math.radians(90 * k)
            blade.location = (0.22 * math.cos(ang), 0.22 * math.sin(ang), 0.2)
            blade.parent = self.imp
        # second tank behind (closed), as on the line drawing
        t2 = C.lathe('D tank2', [(0.0, -0.32), (R_T * 0.7, -0.25), (R_T + t, 0.0), (R_T + t, H_T), (0.0, H_T)],
                     coll, steel, seg=96, closed=True)
        t2.location = (2.35, 1.9, 0)
        C.lathe('D lid2', [(0.0, H_T + 0.06), (R_T + 0.08, H_T + 0.06), (R_T + 0.08, H_T), (0.0, H_T)], coll, steel,
                seg=96, closed=True).location = (2.35, 1.9, 0)
        C.lathe('D motor2', [(0.0, H_T + 0.06), (0.22, H_T + 0.06), (0.22, H_T + 0.62), (0.16, H_T + 0.7), (0.0, H_T + 0.7)],
                coll, dark, seg=64, closed=True).location = (2.35, 1.9, 0)
        # outlet: short steel spout + valve body + amber flow line toward the pump (right, fading)
        sp = C.tube_mesh('D spout', 0.06, 0.035, 0.32, coll, steel, seg=24, axis='Z')
        sp.location = (0, 0, -0.45)
        valve = C.lathe('D valve', [(0.0, -0.62), (0.11, -0.62), (0.11, -0.74), (0.0, -0.74)], coll, dark, seg=32, closed=True)
        self.m_line = C.mat_flow_tube('Dope line', (0.95, 0.42, 0.05), strength=1.4, pulses=5.0, fade_start=False, fade_end=True)
        self.line, _ = C.sweep_tube('D line', coll, [Vector((0, 0, -0.74)), Vector((0, 0, -0.80)), Vector((0.25, 0, -0.86)),
                                                     Vector((1.2, -0.1, -0.86)), Vector((2.4, -0.3, -0.86))], 0.045, self.m_line)
        # granules, bubbles
        self.m_gran = C.mat_solid('PES granules', (0.9, 0.9, 0.88), rough=0.6)
        self.m_bub = C.mat_particle('Bubbles', (0.9, 0.95, 1.0), strength=0.6)
        sph = C.proto_sphere('D sph', coll)
        self.pc_gran = C.point_cloud('D granules', coll, sph, self.m_gran)
        self.pc_bub = C.point_cloud('D bubbles', coll, sph, self.m_bub)
        fl = C.shadow_floor(coll, FLOOR_Z, size=60, name='D_floor')
        C.studio_rig(coll, (0.4, 0.4, 0.4), 1.1, k=0.5, prefix='D_')
        C.contact_shadow(coll, fl, (0.9, 0.7, 0), height=3.4, spot_w=2200.0, lift_w=3500.0, cone=95)
        self.cam = C.new_camera('D_Cam', coll, 50)
        self.K = [
            (0, ((1.0, 0.8, 0.35), -28.0, 20.0, 10.2, 50.0)),
            (9, ((0.45, 0.4, 0.45), -22.0, 17.0, 8.4, 50.0)),
            (17, ((0.45, 0.1, 0.25), -16.0, 13.0, 7.6, 50.0)),
        ]

    def apply(self, f):
        self.imp.rotation_euler = (0, 0, f * 0.35)
        C.set_ctrl(self.m_liq, 'CTRL_cloud', 1.0 - C.ramp(f, 2, 11))
        flow = C.ramp(f, 10, 14)
        C.set_ctrl(self.m_line, 'CTRL_alpha', flow)
        C.set_ctrl(self.m_line, 'CTRL_t', f * 0.25)
        self.line.hide_render = flow <= 0
        g, rg = [], []
        for i in range(26):
            ph = (C.hash01(i, 1) * 0.6 + f * 0.05)
            a = math.radians(-40 + 80 * C.hash01(i, 2)) - math.pi / 2     # in the open front quarter
            r = 0.25 + 0.55 * C.hash01(i, 3)
            z = H_T - 0.1 - ph * 1.1
            size = 0.03 * C.smoothstep((LIQ - 0.25 - z) / 0.6 + 1.0) * C.smoothstep((LIQ - z) / -0.5 + 1.0)
            size = 0.028 * (1 - C.smoothstep((LIQ - z) / 0.5)) if z < LIQ else 0.028
            size *= 1 - C.ramp(f, 6, 11)
            g.append((r * math.cos(a), r * math.sin(a), z))
            rg.append(max(0.0, size) * C.smoothstep((ph) / 0.1))
        C.set_points(self.pc_gran, g, rg)
        b, rb = [], []
        for i in range(30):
            ph = (C.hash01(i, 11) + f * 0.035) % 1.0
            a = math.radians(-42 + 84 * C.hash01(i, 12)) - math.pi / 2
            r = 0.15 + 0.7 * C.hash01(i, 13)
            z = -0.15 + ph * (LIQ + 0.1)
            b.append((r * math.cos(a) + 0.03 * math.sin(f * 0.4 + i), r * math.sin(a), z))
            rb.append(0.022 * (0.6 + 0.6 * C.hash01(i, 14)) * C.smoothstep(ph / 0.15) * C.smoothstep((1 - ph) / 0.12)
                      * C.ramp(f, 3, 7) * (1 - C.ramp(f, 12, 16)))
        C.set_points(self.pc_bub, b, rb)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, **kw):
    return DopeShot(coll)
