"""Shot 'spin' - stage 2: tube-in-orifice spinneret, cut in half (generic construction, illustrative).

Amber dope flows down a conical annular channel and leaves through the ring-shaped orifice; blue
bore fluid flows through the central needle. Together they form a hollow nascent fibre (amber wall,
blue core), also shown cut in half, that falls through a short air gap into the coagulation bath.
Flow is shown by soft streaks drifting downward in both liquids (CTRL_t).
"""
import math

import bpy
from mathutils import Vector

from lib import common as C

Z_BATH = -1.55


def mat_flowing(name, color, sss=0.0, transmission=0.0, streak=0.25, rough=0.18, emit=0.0, z_fade=None):
    """Liquid with soft streaks stretched along Z that drift down with CTRL_t.

    z_fade=(z0, z1): fully transparent below world z0, opaque above z1 (the fibre sinks out of
    sight under the bath surface instead of ending in a hard cut)."""
    mat = bpy.data.materials.new(name)
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Roughness'].default_value = rough
    p.inputs['Coat Weight'].default_value = 0.5
    if sss:
        p.inputs['Subsurface Weight'].default_value = sss
        p.inputs['Subsurface Radius'].default_value = (1.0, 0.5, 0.2)
        p.inputs['Subsurface Scale'].default_value = 0.05
    if transmission:
        p.inputs['Transmission Weight'].default_value = transmission
    tc = N.new('ShaderNodeTexCoord')
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (9.0, 9.0, 1.6)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    t = C.control_value(nt, 'CTRL_t', 0.0)
    cz = N.new('ShaderNodeCombineXYZ')
    L.new(t.outputs[0], cz.inputs['Z'])
    ad = N.new('ShaderNodeVectorMath'); ad.operation = 'ADD'
    L.new(mp.outputs[0], ad.inputs[0]); L.new(cz.outputs[0], ad.inputs[1])
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Detail'].default_value = 2.0
    nz.inputs['Scale'].default_value = 1.0
    L.new(ad.outputs[0], nz.inputs['Vector'])
    cr = N.new('ShaderNodeValToRGB')
    cr.color_ramp.elements[0].position = 0.3
    cr.color_ramp.elements[0].color = (*[c * (1 - streak) for c in color], 1)
    cr.color_ramp.elements[1].position = 0.7
    cr.color_ramp.elements[1].color = (*[min(1, c * (1 + streak)) for c in color], 1)
    L.new(nz.outputs['Fac'], cr.inputs['Fac'])
    L.new(cr.outputs['Color'], p.inputs['Base Color'])
    if emit:
        L.new(cr.outputs['Color'], p.inputs['Emission Color'])
        p.inputs['Emission Strength'].default_value = emit
    if z_fade:
        geo = N.new('ShaderNodeNewGeometry')
        sz = N.new('ShaderNodeSeparateXYZ')
        L.new(geo.outputs['Position'], sz.inputs[0])
        fz = N.new('ShaderNodeMapRange'); fz.interpolation_type = 'SMOOTHSTEP'
        fz.inputs['From Min'].default_value = z_fade[0]; fz.inputs['From Max'].default_value = z_fade[1]
        L.new(sz.outputs['Z'], fz.inputs['Value'])
        tr = N.new('ShaderNodeBsdfTransparent')
        mx = N.new('ShaderNodeMixShader')
        L.new(fz.outputs[0], mx.inputs['Fac'])
        L.new(tr.outputs[0], mx.inputs[1])
        L.new(p.outputs[0], mx.inputs[2])
        L.new(mx.outputs[0], out.inputs['Surface'])
    else:
        L.new(p.outputs[0], out.inputs['Surface'])
    return mat


class SpinShot(C.Shot):
    exposure = 0.1

    def __init__(self, coll):
        super().__init__(coll)
        half = dict(a0=0.0, a1=1.5 * math.pi, closed=True, seg=72)   # front-right quadrant (x>0, y<0) cut away
        steel = C.mat_steel('Spinneret steel', rough=0.28, aniso=0.3)
        steel_dark = C.mat_solid('Spinneret cut face', (0.42, 0.43, 0.45), rough=0.35, metal=1.0)
        zf = (Z_BATH - 0.26, Z_BATH + 0.01)
        self.m_dope = mat_flowing('Dope flowing', (0.62, 0.22, 0.02), sss=0.0, streak=0.35, rough=0.12, z_fade=zf)
        self.m_bore = mat_flowing('Bore fluid flowing', (0.02, 0.08, 0.60), streak=0.4, emit=0.05, z_fade=zf)
        # steel body around the dope chamber (closed profile, r, z)
        body = [(0.20, 0.0), (0.60, 0.0), (0.86, 0.14), (0.86, 1.02), (0.10, 1.02), (0.10, 0.94),
                (0.40, 0.94), (0.40, 0.56), (0.20, 0.16)]
        C.lathe('SP body', body, coll, steel, **half)
        dope = [(0.10, -0.002), (0.20, -0.002), (0.20, 0.16), (0.40, 0.56), (0.40, 0.94), (0.10, 0.94)]
        C.lathe('SP dope', dope, coll, self.m_dope, **half)
        needle = [(0.07, -0.002), (0.10, -0.002), (0.10, 1.3), (0.07, 1.3)]
        C.lathe('SP needle', needle, coll, steel, **half)
        bore = [(0.0, -0.002), (0.07, -0.002), (0.07, 1.3), (0.0, 1.3)]
        C.lathe('SP bore', bore, coll, self.m_bore, **half)
        # dope feed pipe entering the chamber from the left (full round, outside the body)
        pipe = C.tube_mesh('SP dope inlet', 0.09, 0.06, 0.9, coll, steel, seg=40)
        pipe.location = (-1.25, 0.0, 0.78)
        # nascent fibre below the orifice: wall necks from 0.20 to 0.16 (drawn), core 0.10 -> 0.095
        prof_w, prof_c = [], []
        zs = [0.0, -0.08, -0.25, -0.5, -0.9, -1.3, Z_BATH, Z_BATH - 0.3]
        for i, z in enumerate(zs):
            t = min(1.0, -z / 0.5)
            ro = C.lerp(0.20, 0.16, C.smoothstep(t))
            ri = C.lerp(0.10, 0.096, C.smoothstep(t))
            prof_w.append((ro, z))
            prof_c.append((ri, z))
        wall = [(r, z) for r, z in prof_w] + [(r, z) for r, z in reversed(prof_c)]
        C.lathe('SP fibre wall', wall, coll, self.m_dope, **half)
        core = [(0.0, prof_c[0][1])] + prof_c + [(0.0, prof_c[-1][1])]
        C.lathe('SP fibre core', core, coll, self.m_bore, **half)
        # coagulation bath: water surface with a soft radial fade and a ripple ring around the fibre
        self.m_water = self.mat_water()
        bm_r = [(0.0, 0.0)] + [(0.04 + 0.03 * i, 0.0) for i in range(42)]
        surf = C.lathe('SP bath surface', bm_r, coll, self.m_water, seg=96)
        surf.location = (0, 0, Z_BATH)
        self.surf = surf
        C.studio_rig(coll, (0, 0, 0.0), 0.75, k=0.42, prefix='SP_', rot_z=40.0)
        floor_fill = C.area_light('SP_under', coll, (0.6, -2.5, -2.2), (0, 0, -0.5), 3.0, 3.0, 90.0, (0.85, 0.95, 1.0))
        self.cam = C.new_camera('SP_Cam', coll, 50)
        self.K = [
            (14, ((0.0, 0.0, 0.15), 30.0, 22.0, 7.2, 50.0)),
            (22, ((0.0, 0.0, 0.25), 40.0, 17.0, 6.6, 50.0)),
            (28, ((0.0, 0.0, -0.35), 44.0, 13.0, 5.8, 55.0)),
            (33, ((0.0, 0.0, -1.20), 44.0, 18.0, 4.4, 60.0)),
            (36, ((0.0, 0.0, -1.45), 44.0, 26.0, 3.9, 60.0)),
        ]

    def mat_water(self):
        """Bath surface as a faint, light ripple pattern around the entering fibre (pass 2).

        Pass 1 used a transmissive water disc (r 2.6) that rendered as a dark grey, half-opaque blob
        on the light page. Now the surface is a small (r < 1.05) mostly transparent patch of pale cyan
        ripple crests (emission only: a glossy layer sparkled at 24 spp), so it reads as water on
        #080b13 and only as a faint cool tint on #f3f5f9. Nothing in it is dark."""
        mat = bpy.data.materials.new('Bath water')
        nt, N, L = C._nodes(mat)
        out = N.new('ShaderNodeOutputMaterial')
        em = N.new('ShaderNodeEmission')
        em.inputs['Color'].default_value = (0.62, 0.88, 0.95, 1)
        em.inputs['Strength'].default_value = 1.4
        tc = N.new('ShaderNodeTexCoord')
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        cx = N.new('ShaderNodeCombineXYZ')
        L.new(sep.outputs['X'], cx.inputs['X']); L.new(sep.outputs['Y'], cx.inputs['Y'])
        ln = N.new('ShaderNodeVectorMath'); ln.operation = 'LENGTH'
        L.new(cx.outputs[0], ln.inputs[0])
        t = C.control_value(nt, 'CTRL_t', 0.0)
        # ripples: sin(k r - t), damped with r
        m1 = N.new('ShaderNodeMath'); m1.operation = 'MULTIPLY'; m1.inputs[1].default_value = 28.0
        L.new(ln.outputs['Value'], m1.inputs[0])
        m2 = N.new('ShaderNodeMath'); m2.operation = 'SUBTRACT'
        L.new(m1.outputs[0], m2.inputs[0]); L.new(t.outputs[0], m2.inputs[1])
        sn = N.new('ShaderNodeMath'); sn.operation = 'SINE'
        L.new(m2.outputs[0], sn.inputs[0])
        dmp = N.new('ShaderNodeMapRange')
        dmp.inputs['From Min'].default_value = 0.2; dmp.inputs['From Max'].default_value = 0.95
        dmp.inputs['To Min'].default_value = 1.0; dmp.inputs['To Max'].default_value = 0.0
        L.new(ln.outputs['Value'], dmp.inputs['Value'])
        hm = N.new('ShaderNodeMath'); hm.operation = 'MULTIPLY'
        L.new(sn.outputs[0], hm.inputs[0]); L.new(dmp.outputs[0], hm.inputs[1])
        # coverage: a faint base film plus brighter crests, all inside r < 1.2
        crest = N.new('ShaderNodeMapRange'); crest.interpolation_type = 'SMOOTHSTEP'
        crest.inputs['From Min'].default_value = 0.0; crest.inputs['From Max'].default_value = 1.0
        L.new(hm.outputs[0], crest.inputs['Value'])
        cov = N.new('ShaderNodeMapRange')
        cov.inputs['To Min'].default_value = 0.05; cov.inputs['To Max'].default_value = 0.24
        L.new(crest.outputs[0], cov.inputs['Value'])
        fd = N.new('ShaderNodeMapRange'); fd.interpolation_type = 'SMOOTHERSTEP'
        fd.inputs['From Min'].default_value = 1.05; fd.inputs['From Max'].default_value = 0.25
        L.new(ln.outputs['Value'], fd.inputs['Value'])
        fa = N.new('ShaderNodeMath'); fa.operation = 'MULTIPLY'
        L.new(fd.outputs[0], fa.inputs[0]); L.new(cov.outputs[0], fa.inputs[1])
        a = C.control_value(nt, 'CTRL_alpha', 1.0)
        fb = N.new('ShaderNodeMath'); fb.operation = 'MULTIPLY'
        L.new(fa.outputs[0], fb.inputs[0]); L.new(a.outputs[0], fb.inputs[1])
        tr = N.new('ShaderNodeBsdfTransparent')
        mx = N.new('ShaderNodeMixShader')
        L.new(fb.outputs[0], mx.inputs['Fac'])
        L.new(tr.outputs[0], mx.inputs[1])
        L.new(em.outputs[0], mx.inputs[2])
        L.new(mx.outputs[0], out.inputs['Surface'])
        return mat

    def apply(self, f):
        C.set_ctrl(self.m_dope, 'CTRL_t', f * 0.18)
        C.set_ctrl(self.m_bore, 'CTRL_t', f * 0.22)
        C.set_ctrl(self.m_water, 'CTRL_t', f * 0.9)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, **kw):
    return SpinShot(coll)
