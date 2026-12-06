"""Shot 'micro' (76-162, stages S4-S7): chip edge, FAU, light, spiral search, dither, glue, UV cure.

Modelled in mm under a root scaled U = 10 (1 BU = 0.1 mm). Chip facet plane x = 0 (chip at x < 0),
optical axis +X, waveguide plane z = 0, array pitch 0.25 along Y. FAU end face at x = g (gap 0.30 ->
0.18, not to scale), the FAU frame has its origin at the end-face centre.
The close-up floats as a bounded patch: a VIEW-ALIGNED (screen-space) superellipse mask centred on the
frame, 0.40 x 0.31 of the frame width, p 2.5, smootherstep fade from 0.86 (REVIEW1 item 2: every surface
at the same pixel gets the same value, so a near object leaving the patch never punches a hole through a
far one). HOLDOUT for opaque surfaces, transparent for glass and glows.
Light is illustrative (IR drawn cyan): every glow = bright core + saturated cyan halo with alpha falloff.
Coupling per channel c_i = exp(-(dy_i^2 + dz_i^2) / w^2) * exp(-(theta / 3 deg)^2) * exp(-(dx_i / 0.02)^2)
(w = 0.035; dy/dz = core minus beam axis at the FAU face from the FAU's rigid pose; dx_i = the core's
x shift from the yaw, so a theta-z error lights the outer channels last).
"""
import math

import bmesh
import bpy
from mathutils import Euler, Matrix, Vector

from lib import common as C

U = 10.0                                   # BU per mm
YS = [(-0.875 + 0.25 * i) for i in range(8)]
Y_REF = -0.125
W_C = 0.035
CORE = (0.95, 0.99, 1.0)                   # #f2fdff
HALO = (0.04, 0.58, 0.74)                  # #38c9df
UV_CORE = (0.80, 0.72, 1.0)                # #e6dcff
UV_HALO = (0.27, 0.15, 1.0)                # #8f6bff
FAU_L, FAU_W = 4.2, 2.8
LID_L = 3.0
T8 = math.tan(math.radians(8.0))
FAU_EDGE_SKIP_FRONT = False      # REVIEW4 item 5: drop the end-face edges along the fibre plane

# camera keys: frame -> (az, el, FW mm); target = J (+ small offsets)
CAM_TZ = -0.36            # S4 target below the gap: the chip's front face and submount fit above the frame bottom
S6_FW = 3.4               # REVIEW3 item 1: 2.8 -> 3.4: without the oval patch the eight channels and some chip / FAU
                          # on both sides of the facet must fit the frame by their own fades (S6 push-in is gentler)
S4_EL = 22.0              # S4 elevation at the end of the hold
SWING = (92.0, 100.0)     # S4 -> S5 camera swing (frames)
TZ_RAMP = (93.0, 100.0)   # the target rises from CAM_TZ to the gap
CAM = [(76, -14.0, 19.0, 6.3), (SWING[0], -20.0, S4_EL, 6.0), (SWING[1], -55.0, 28.0, 4.4), (115, -58.0, 28.0, 4.2),
       (121, -60.0, 30.0, S6_FW), (132, -60.0, 30.0, S6_FW), (141, -40.0, 26.0, 6.5), (162, -34.0, 28.0, 6.2)]
LENS = 85.0

# spiral search (S5)
SP_B = 0.10                                 # pitch per turn (mm; scan range not to scale)
SP_TEND = 10.75                             # spiral time at the stop (frames of constant speed + ease-out)
SP_PHI_END = 6.0 * math.pi                  # 3 turns
SP_S_END = SP_B * SP_PHI_END ** 2 / (4 * math.pi)
SP_V = SP_S_END / SP_TEND
P_HIT = (0.016, -0.015)                     # FAU (dy, dz) at the hit: within 0.6 w of the axis, residual for S6
SP_C = (P_HIT[0] - SP_B * SP_PHI_END / (2 * math.pi), P_HIT[1])
P_S4 = (0.20, 0.10)
FAU_MOVE = (93.0, 96.0)                     # S4 pose -> spiral start (must end at 96, where the spiral starts)


def sp_tau(f):
    """Spiral time: constant speed 96-106, ease-out to a stop at 107.5."""
    t = f - 96.0
    if t <= 0:
        return 0.0
    if t <= 10.0:
        return t
    if t <= 11.5:
        u = t - 10.0
        return 10.0 + u - u * u / 3.0
    return SP_TEND


def sp_pos(tau):
    s = SP_V * tau
    phi = math.sqrt(4 * math.pi * s / SP_B)
    r = SP_B * phi / (2 * math.pi)
    return (SP_C[0] + r * math.cos(phi), SP_C[1] + r * math.sin(phi)), phi


def dither_r(f):
    return (0.03 * math.exp(-math.log(10.0) * C.clamp01((f - 117.0) / 14.0))) * C.ramp(f, 115.0, 117.5) * (1 - C.ramp(f, 130.0, 132.0))


DITHER_VIS = 3.4        # S6: the dither circle is DRAWN (FAU pose + loop trail) at 3.4x the model radius so it reads
                        # at 390 px; the coupling uses the model radius (dither amplitude 不按比例 / 示意)


def fau_offset(f, visual=True):
    """(dy, dz) of the FAU (reference channel minus its beam axis), mm. visual=False: the model offset the
    coupling is computed from (differs only in the S6 dither radius)."""
    if f <= FAU_MOVE[0]:
        return P_S4
    if f <= FAU_MOVE[1]:
        t = C.ramp(f, *FAU_MOVE)
        return (C.lerp(P_S4[0], SP_C[0], t), C.lerp(P_S4[1], SP_C[1], t))
    if f <= 115:
        p, _ = sp_pos(sp_tau(f))
        return p
    # S6: dither around a centre that eases from the hit position onto the axis (r ramps in from 115)
    t = C.ramp(f, 117, 131)
    cx, cy = C.lerp(P_HIT[0], 0.0, t), C.lerp(P_HIT[1], 0.0, t)
    r = dither_r(f) * (DITHER_VIS if visual else 1.0)
    w = 2 * math.pi * (f - 116.0) / 4.0
    return (cx + r * math.cos(w), cy + r * math.sin(w))


def fau_state(f, visual=True):
    dy, dz = fau_offset(f, visual)
    g = 0.30 - 0.12 * C.ramp(f, 126, 131)
    g += 0.02 * math.sin(2 * math.pi * (f - 84.0) / 4.5) * C.ramp(f, 84, 85.5) * (1 - C.ramp(f, 91.5, 93))
    thz = 1.5 * (1 - C.ramp(f, 118, 130))
    thy = 1.0 * (1 - C.ramp(f, 118, 130))
    return g, dy, dz, thz, thy


def fau_z0_shift(f):
    """Final audit: vertical shift (mm) of the FAU's own Z0 fade band. It follows the FAU's visual dz from the spiral
    start on (96-131: the band moves exactly with the spiral and the dither, so the FAU is never cut deeper when the
    spiral moves it down). The S4 pose's +0.10 is taken out over the S4 -> spiral-start move (FAU_MOVE, 93-96), so the
    shift is exactly 0 up to 93 and again from 132 (dz = 0 there): frames outside 93-131 render as before."""
    dz = fau_state(f)[2]
    return dz - P_S4[1] * (1.0 - C.ramp(f, *FAU_MOVE))


def fau_matrix(g, dy, dz, thz, thy):
    return (Matrix.Translation((g, dy - 0.0, dz)) @ Matrix.Rotation(math.radians(thz), 4, 'Z') @
            Matrix.Rotation(math.radians(thy), 4, 'Y'))


def coupling(f):
    g, dy, dz, thz, thy = fau_state(f, visual=False)
    M = fau_matrix(g, dy, dz, thz, thy)
    th = math.hypot(thz, thy)
    cs, pts = [], []
    for y in YS:
        p = M @ Vector((0.0, y, 0.0))
        ddy, ddz = p.y - y, p.z
        dx = p.x - g
        c = math.exp(-(ddy * ddy + ddz * ddz) / (W_C * W_C)) * math.exp(-(th / 3.0) ** 2) * math.exp(-(dx / 0.02) ** 2)
        cs.append(c)
        pts.append(p)
    return cs, pts


def received(f):
    """Received power per channel p_i = c_i x gap gain (a smaller gap loses less of the diverging beam):
    0.78 at the 0.30 gap -> 1.0 at 0.18 (f126-131), so the climb ends at its maximum at 130-135."""
    cs, pts = coupling(f)
    gk = 0.78 + 0.22 * C.ramp(f, 126, 131)
    return [c * gk for c in cs], cs


def light_on(f):
    """Beams / waveguides present (S4 onward)."""
    return C.ramp(f, 85, 88)


# ------------------------------------------------------------------ materials
def mat_silicon(name):
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.026, 0.029, 0.036), metal=0.35, rough=0.24, spec=0.35)
    p.inputs['Thin Film Thickness'].default_value = 0.0
    p.inputs['Thin Film IOR'].default_value = 1.45
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_wg(name):
    """Waveguide core light: emission behind a front running along world +X (CTRL_front, BU),
    core colour near white with a cyan tint; CTRL_level scales it."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 0.0)
    front = C.ctrl(nt, 'CTRL_front', -100.0)
    g = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(g.outputs['Position'], sep.inputs[0])
    d = C.mnode(N, L, 'SUBTRACT', front, sep.outputs['X'])            # > 0 behind the front
    lit = N.new('ShaderNodeMapRange'); lit.interpolation_type = 'SMOOTHSTEP'
    lit.inputs['From Min'].default_value = -0.6
    lit.inputs['From Max'].default_value = 0.6
    L.new(d, lit.inputs['Value'])
    head = N.new('ShaderNodeMapRange'); head.interpolation_type = 'SMOOTHSTEP'
    head.inputs['From Min'].default_value = 3.0
    head.inputs['From Max'].default_value = 0.0
    L.new(C.mnode(N, L, 'ABSOLUTE', d), head.inputs['Value'])
    stren = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'ADD', lit.outputs['Result'], C.mnode(N, L, 'MULTIPLY', head.outputs['Result'], 1.5)), lvl)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (0.02, 0.45, 0.80, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', stren, 0.85), em.inputs['Strength'])
    # unlit: a faint waveguide ridge
    p = C.principled(N, (0.07, 0.08, 0.09), metal=0.3, rough=0.25)
    add = N.new('ShaderNodeAddShader')
    L.new(p.outputs[0], add.inputs[0])
    L.new(em.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return m


def mat_beam(name, core=(0.62, 0.95, 1.0), halo=HALO, strength=3.6, fade_len_axis='X', face_pow=1.3, along_k=0.55):
    """Soft beam cone: facing-based core/halo glow, alpha also fading along the object's local X
    (0 at the apex end -> fades toward the far end, CTRL_len = local length)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 1.0)
    ln = C.ctrl(nt, 'CTRL_len', 1.0)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    t = C.mnode(N, L, 'DIVIDE', sep.outputs['X'], ln, clamp_=True)
    along = C.mnode(N, L, 'SUBTRACT', 1.0, C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', t, 1.5), along_k))
    a = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', face, face_pow), along), lvl, clamp_=True)
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*halo, 1)
    mixc.inputs['B'].default_value = (*core, 1)
    L.new(C.mnode(N, L, 'POWER', face, 3.0), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(C.mnode(N, L, 'MULTIPLY', a, strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(a, mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def mat_thread(name, color=(0.30, 0.86, 1.0), strength=5.0, alpha=0.85, far=0.55):
    """Exit-beam core: a fine bright thread (1-2 px at 1200 px), alpha falling to `far` at the FAU end
    (local X / CTRL_len). CTRL_level scales both."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 0.0)
    ln = C.ctrl(nt, 'CTRL_len', 1.0)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    t = C.mnode(N, L, 'DIVIDE', sep.outputs['X'], ln, clamp_=True)
    g = C.mnode(N, L, 'SUBTRACT', 1.0, C.mnode(N, L, 'MULTIPLY', t, 1.0 - far))
    a = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', g, lvl), alpha, clamp_=True)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', g, lvl), strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(a, mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def mat_radial_disc(name, color, strength, sigma_bu):
    """Disc in its local YZ plane: gaussian emission + alpha (wash on the end face)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 0.0)
    tc = N.new('ShaderNodeTexCoord')
    ln = N.new('ShaderNodeVectorMath'); ln.operation = 'LENGTH'
    L.new(tc.outputs['Object'], ln.inputs[0])
    gss = C.mnode(N, L, 'EXPONENT', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'POWER', C.mnode(N, L, 'DIVIDE', ln.outputs['Value'], sigma_bu), 2.0), -0.5))
    a = C.mnode(N, L, 'MULTIPLY', gss, lvl, clamp_=True)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', a, strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'MULTIPLY', a, 0.9), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def mat_core_line(name):
    """Fibre core glow running back along the fibre (+X local), fading over CTRL_len (BU)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 0.0)
    ln = C.ctrl(nt, 'CTRL_len', 30.0)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    t = C.mnode(N, L, 'DIVIDE', sep.outputs['X'], ln, clamp_=True)
    fall = C.mnode(N, L, 'POWER', C.mnode(N, L, 'SUBTRACT', 1.0, t), 1.6)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])
    a = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', fall, C.mnode(N, L, 'POWER', face, 0.8)), lvl, clamp_=True)
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*HALO, 1)
    mixc.inputs['B'].default_value = (*CORE, 1)
    L.new(C.mnode(N, L, 'POWER', face, 2.5), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(C.mnode(N, L, 'MULTIPLY', a, 11.0), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(a, mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def mat_fibre(name):
    """Fibre (cladding drawn as a pale opaque rod so the 8 channels read inside the clear block) whose
    core light runs back along +X local (CTRL_level, fading over CTRL_len mm from the end face)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 0.0)
    ln = C.ctrl(nt, 'CTRL_len', 3.0)
    p = C.principled(N, (0.42, 0.50, 0.56), rough=0.3, coat=0.5, coat_rough=0.05)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    t = C.mnode(N, L, 'DIVIDE', sep.outputs['X'], ln, clamp_=True)
    fall = C.mnode(N, L, 'POWER', C.mnode(N, L, 'SUBTRACT', 1.0, t), 1.8)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*HALO, 1)
    mixc.inputs['B'].default_value = (0.55, 0.95, 1.0, 1)
    L.new(C.mnode(N, L, 'POWER', face, 4.0), mixc.inputs['Factor'])
    L.new(mixc.outputs['Result'], p.inputs['Emission Color'])
    core = C.mnode(N, L, 'POWER', face, 3.0)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', fall, lvl), core), 1.6), p.inputs['Emission Strength'])
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_epoxy(name):
    """Clear epoxy, NOT refractive (REVIEW1 item 6: refraction turned the beams behind it into dark teeth
    and hid the cores): a tinted Transparent body that thickens toward the silhouette (so the meniscus
    reads on both pages) + a Fresnel glossy coat. Wet: sharp highlights (rough 0.03); cured (CTRL_cure 1):
    rough 0.30 and a slight milky body. CTRL_uv: faint violet glow (the UV pool on the bead).
    Emitters behind it (core spots) stay visible through it."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    cure = C.ctrl(nt, 'CTRL_cure', 0.0)
    uv = C.ctrl(nt, 'CTRL_uv', 0.0)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.45
    rim = C.mnode(N, L, 'POWER', lw.outputs['Facing'], 2.0)
    body_a = C.mnode(N, L, 'ADD', C.mnode(N, L, 'ADD', 0.04, C.mnode(N, L, 'MULTIPLY', rim, 0.30)),
                     C.mnode(N, L, 'MULTIPLY', cure, 0.16), clamp_=True)
    # REVIEW4 item 7: CTRL_opaque (0..1) closes the transparent part of the body (deterministic alpha, no grain)
    opq = C.ctrl(nt, 'CTRL_opaque', 0.0)
    body_a = C.mnode(N, L, 'ADD', body_a, C.mnode(N, L, 'MULTIPLY', opq, C.mnode(N, L, 'SUBTRACT', 1.0, body_a)), clamp_=True)
    df = N.new('ShaderNodeBsdfDiffuse')
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (0.74, 0.86, 0.92, 1)
    mixc.inputs['B'].default_value = (0.86, 0.85, 0.80, 1)
    L.new(cure, mixc.inputs['Factor'])
    # REVIEW4 item 7: the opaque (cured) bead takes a satin mid tone so the core spots in front of it still read
    mixo = N.new('ShaderNodeMix'); mixo.data_type = 'RGBA'
    L.new(mixc.outputs['Result'], mixo.inputs['A'])
    mixo.inputs['B'].default_value = (*EPOXY_OPAQUE_COLOR, 1)
    L.new(opq, mixo.inputs['Factor'])
    L.new(mixo.outputs['Result'], df.inputs['Color'])
    em = N.new('ShaderNodeEmission')
    L.new(mixo.outputs['Result'], em.inputs['Color'])
    em.inputs['Strength'].default_value = 0.05
    body = N.new('ShaderNodeAddShader')
    L.new(df.outputs[0], body.inputs[0]); L.new(em.outputs[0], body.inputs[1])
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (0.97, 0.985, 1.0, 1)
    mxb = N.new('ShaderNodeMixShader')
    L.new(body_a, mxb.inputs['Fac'])
    L.new(tr.outputs[0], mxb.inputs[1]); L.new(body.outputs[0], mxb.inputs[2])
    gl = N.new('ShaderNodeBsdfGlossy')
    L.new(C.mnode(N, L, 'ADD', 0.03, C.mnode(N, L, 'MULTIPLY', cure, 0.27)), gl.inputs['Roughness'])
    fr = N.new('ShaderNodeFresnel')
    fr.inputs['IOR'].default_value = 1.52
    gk = C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'ADD', fr.outputs[0], 0.02), C.mnode(N, L, 'SUBTRACT', 0.9, C.mnode(N, L, 'MULTIPLY', cure, 0.45)))
    cm = N.new('ShaderNodeCombineColor')
    for k in range(3):
        L.new(gk, cm.inputs[k])
    L.new(cm.outputs[0], gl.inputs['Color'])
    ad = N.new('ShaderNodeAddShader')
    L.new(mxb.outputs[0], ad.inputs[0]); L.new(gl.outputs[0], ad.inputs[1])
    emu = N.new('ShaderNodeEmission')
    emu.inputs['Color'].default_value = (*UV_HALO, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'MULTIPLY', uv, 0.9), C.mnode(N, L, 'ADD', 0.25, rim)), emu.inputs['Strength'])
    ad2 = N.new('ShaderNodeAddShader')
    L.new(ad.outputs[0], ad2.inputs[0]); L.new(emu.outputs[0], ad2.inputs[1])
    L.new(ad2.outputs[0], out.inputs['Surface'])
    return m


def mat_needle(name):
    """Brushed MID stainless (REVIEW2 item 4: sRGB ~120-170 on both pages, not white): partly metallic (the
    dark studio world would turn a pure mirror black), anisotropic along the tube, a faint facing sheen."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = C.principled(N, (0.19, 0.20, 0.21), metal=0.6, rough=0.32, spec=0.5, aniso=0.6)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    p.inputs['Emission Color'].default_value = (0.60, 0.63, 0.67, 1)
    L.new(C.mnode(N, L, 'MULTIPLY', C.mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing']), 0.03), p.inputs['Emission Strength'])
    L.new(p.outputs[0], out.inputs['Surface'])
    return m


def mat_drop(name):
    """Glue drop (REVIEW2 item 4): clear epoxy that must read at 390 px, so a denser pale body than the bead,
    a faint cyan tint from the cores, Fresnel rim, and a sharp glossy for one bright specular point
    (the needle catch light is linked to the drop too)."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.45
    rim = C.mnode(N, L, 'POWER', lw.outputs['Facing'], 1.8)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (0.70, 0.93, 0.98, 1)
    L.new(C.mnode(N, L, 'ADD', 0.18, C.mnode(N, L, 'MULTIPLY', rim, 0.75)), em.inputs['Strength'])
    gl = N.new('ShaderNodeBsdfGlossy')
    gl.inputs['Roughness'].default_value = 0.04
    gl.inputs['Color'].default_value = (1.0, 1.0, 1.0, 1)
    ad = N.new('ShaderNodeAddShader')
    L.new(em.outputs[0], ad.inputs[0])
    L.new(gl.outputs[0], ad.inputs[1])
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (0.86, 0.96, 1.0, 1)
    mx = N.new('ShaderNodeMixShader')
    L.new(C.mnode(N, L, 'ADD', 0.30, C.mnode(N, L, 'MULTIPLY', rim, 0.62), clamp_=True), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(ad.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


FADE_HOLDOUT = True       # REVIEW2 item 5: TIME fades of opaque parts mix with HOLDOUT (deterministic alpha). A mix
                          # of a Transparent BSDF and a lit BSDF is sampled per path, so partial alpha stayed grainy
                          # on the UV heads even at 96 spp; with HOLDOUT the same frame is clean at 32 spp.


def mat_fade_alpha(mat, axis_a=None, axis_b=None, ref=None, axis_holdout=False):
    """Wrap a material's surface: an optional static axis fade along X (1 at axis_a -> 0 at axis_b, smoothstep;
    Transparent, so a fading sleeve never cuts a hole in a part behind it) in the object's own space, or in the
    space of `ref` (REVIEW3 item 1: the needle fades along a WORLD-FIXED axis through the dispense point, so it
    slides in and out of its own fade instead of crossing the frame edge), and the CTRL_alpha TIME fade
    (HOLDOUT: deterministic alpha, no grain; the UV heads fade in in place with it, REVIEW4 item 4)."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    if axis_a is not None:
        tc = N.new('ShaderNodeTexCoord')
        if ref is not None:
            tc.object = ref
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'
        mr.inputs['From Min'].default_value = axis_b
        mr.inputs['From Max'].default_value = axis_a
        L.new(sep.outputs['X'], mr.inputs['Value'])
        # REVIEW3: the parts that SLIDE through a world-fixed fade use HOLDOUT (no alpha grain on the metal while
        # their tip crosses the band; the faint FAU glass behind them is the only thing they could hide)
        tr = N.new('ShaderNodeHoldout' if axis_holdout else 'ShaderNodeBsdfTransparent')
        mx = N.new('ShaderNodeMixShader')
        L.new(mr.outputs['Result'], mx.inputs['Fac'])
        L.new(tr.outputs[0], mx.inputs[1])
        L.new(src, mx.inputs[2])
        src = mx.outputs[0]
    a = C.ctrl(nt, 'CTRL_alpha', 1.0)
    ho = N.new('ShaderNodeHoldout' if FADE_HOLDOUT else 'ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(a, mx.inputs['Fac'])
    L.new(ho.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


# ------------------------------------------------------------------ geometry helpers (mm)
def mbox(name, lo, hi, mat, coll, parent, bevel=0.0):
    return C.box_minmax(name, lo, hi, mat, coll, bevel=bevel, segs=2, parent=parent)


def uv_sphere(name, coll, mat, parent, r=1.0, seg=24):
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2, radius=r)
    ob = C._bm_object(name, bm, mat, coll)
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.parent = parent
    ob.visible_shadow = False
    return ob


def cone_x(name, coll, mat, parent, length, r0, r1, seg=24):
    """Open cone along local +X from r0 (x=0) to r1 (x=length)."""
    bm = bmesh.new()
    ra, rb = [], []
    for k in range(seg):
        a = 2 * math.pi * k / seg
        ra.append(bm.verts.new((0.0, r0 * math.cos(a), r0 * math.sin(a))))
        rb.append(bm.verts.new((length, r1 * math.cos(a), r1 * math.sin(a))))
    for k in range(seg):
        j = (k + 1) % seg
        bm.faces.new((ra[k], ra[j], rb[j], rb[k]))
    ob = C._bm_object(name, bm, mat, coll)
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.parent = parent
    ob.visible_shadow = False
    return ob


def tube_u_bm(pts, us, radius, seg=8):
    """Tube along points with per-point UV.x values (trail alpha)."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    n = len(pts)
    rings = []
    prev = None
    for i, p in enumerate(pts):
        t = (pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)])
        if t.length < 1e-12:
            t = Vector((0, 1, 0))
        t.normalize()
        ref = prev if prev is not None else (Vector((1, 0, 0)) if abs(t.x) < 0.9 else Vector((0, 0, 1)))
        nrm = (ref - t * ref.dot(t))
        nrm = nrm.normalized() if nrm.length > 1e-9 else Vector((1, 0, 0))
        prev = nrm
        bi = t.cross(nrm)
        rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * k / seg) + bi * math.sin(2 * math.pi * k / seg)) * radius)
                      for k in range(seg)])
    for i in range(n - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
            for loop, ii in zip(f.loops, (i, i, i + 1, i + 1)):
                loop[uv].uv = (us[ii], 0.0)
            f.smooth = True
    return bm


def rrect_yz(w, h, r, n=6):
    pts = []
    for cy, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((cy + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def fau_block(name, coll, mat, parent, length, z0, z1, width=FAU_W, bevel=0.02):
    """Glass block in the FAU frame: x from the slanted end face (x = z tan 8deg) to `length`."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        x = (v.co.x + 0.5) * length
        z = z0 + (v.co.z + 0.5) * (z1 - z0)
        if x < 1e-9:
            x = z * T8
        v.co = Vector((x, v.co.y * width, z))
    ob = C._bm_object(name, bm, mat, coll)
    bv = ob.modifiers.new('bevel', 'BEVEL')
    bv.width = bevel
    bv.segments = 2
    ob.parent = parent
    return ob


def fau_block_edges(length, z0, z1, width=FAU_W, skip_front_inner=None):
    """The 12 edges of fau_block() as point pairs (FAU frame). The front end face is slanted (x = z tan 8 deg).
    skip_front_inner: leave out the end-face edge that runs along the fibre plane (right beside the 8 cores)."""
    if skip_front_inner is None:
        skip_front_inner = FAU_EDGE_SKIP_FRONT
    xf = lambda z: z * T8
    hy = width / 2.0
    zin = z0 if z0 > 0 else z1          # the end-face edge next to the fibre plane (lid bottom / substrate top)
    out = []
    for y in (-hy, hy):
        for z in (z0, z1):
            out.append((Vector((xf(z), y, z)), Vector((length, y, z))))              # along X
        out.append((Vector((xf(z0), y, z0)), Vector((xf(z1), y, z1))))              # front vertical (slanted)
        out.append((Vector((length, y, z0)), Vector((length, y, z1))))              # back vertical
    for z in (z0, z1):
        if not (skip_front_inner and z == zin):
            out.append((Vector((xf(z), -hy, z)), Vector((xf(z), hy, z))))         # front, along Y
        out.append((Vector((length, -hy, z)), Vector((length, hy, z))))             # back, along Y
    return out


def rod_bm(bm, p0, p1, r, seg=8):
    """Add a capped round rod from p0 to p1 to bm."""
    d = p1 - p0
    q = Vector((0.0, 0.0, 1.0)).rotation_difference(d.normalized())
    M = Matrix.Translation((p0 + p1) / 2.0) @ q.to_matrix().to_4x4()
    bmesh.ops.create_cone(bm, cap_ends=True, segments=seg, radius1=r, radius2=r, depth=d.length + 2 * r, matrix=M)


# ------------------------------------------------------------------ the shot
BEAM_HALF = math.radians(3.5)               # exit-beam half angle (thin thread + low-alpha halo)
NEEDLE_AZ, NEEDLE_EL = 75.0, 60.0           # REVIEW2 item 4: steep, from the right-upper side: on screen it descends
                                            # from the upper right at ~62 deg (S7 camera at f141)
NEEDLE_Y = -1.0                             # dispense point: middle-front of the joint (inner 60 % of the patch)
NEEDLE_BEVEL = 40.0                         # tip cut tilted toward the camera so the dark bore reads
UV_HEADS = ((150.0, 52.0, 1.45), (196.0, 42.0, 1.70), (236.0, 50.0, 1.55))   # az, el, tip distance (mm)
UV_R = 0.34                                 # sleeve radius (d 0.68, not to scale; REVIEW3: 0.8 crossed the frame top)
UV_FER = 0.36                               # ferrule length
UV_IN = (145.0, 147.5)                      # REVIEW4 item 4: in-place HOLDOUT time fade-in (no slide in / out)
UV_SLEEVE = (0.16, 0.165, 0.175)            # REVIEW2 item 6: satin mid-grey anodised (black left dark smoke on #f3f5f9)
UV_FADE = (0.42, 0.85)                      # axis fade from the rest tip (mm, world-fixed): tip + ~1 sleeve diameter
NEEDLE_FADE = (1.37, 2.07)                  # needle fade along its axis from the dispense point (world-fixed, mm)
NEEDLE_TIME = (137.9, 138.9, 146.3, 147.1)   # REVIEW4 item 3: time fade in / out of the needle's first / last sliver
NEEDLE_TRAVEL = 2.0                         # REVIEW4 item 3: in / out travel along the axis (was 4.0: popped in 1 frame)
# REVIEW3 item 1: object-axis fades instead of the oval patch. Safe rectangle (fractions of the frame WIDTH from the
# centre: 0.41 = 82 % of the width, 0.30 = 80 % of the height) and fade widths (x FW): chip back, FAU / fibres, sides
FADE_SAFE = (0.42, 0.31)
FADE_W = (0.05, 0.20, 0.045, 0.045)   # REVIEW4 item 6: was 0.09 / 0.20 / 0.07 / 0.07 (dark-part bands 6.5-10 % of the width)
FADE_INSET = 0.3
# REVIEW4 item 5: FAU glass (body, base alpha, rim alpha, base emission, rim emission) and edge lines (colour, strength,
# alpha), edge radius (mm); was body (0.55, 0.78, 0.84), alpha 0.06 / 0.5, emission 0.08 / 0.7 (a grey haze box on #f3f5f9)
FAU_GLASS = ((0.62, 0.86, 0.92), 0.05, 0.08, 2.0, 2.4)   # bright (>= page luma): no grey on #f3f5f9, a tint on #080b13
FAU_EDGE = ((0.55, 0.88, 0.95), 1.6, 0.7)
FAU_EDGE_R = 0.0065
# REVIEW4 item 2: time-driven Z0 sweep of the submount and the die's front face (start, submount sunk, end): in the S4
# hold, before the S4 -> S5 swing (the swing and the chip-back bound alone give dLight 3.3-3.8 at 92-94, 5.1-5.8 at
# 95-96, so a sweep overlapping them could not stay <= 4); then the thin top strip follows the solved Y0 bound
DIE_SWEEP = (81.0, 86.3, 90.2)
DIE_STRIP = (89.2, 92.2)
# REVIEW4 item 1: two-tone S5 / S6 lines: core radius factor (x the pass-4 radius), core strength, sheath radius factor
# (x the core) and the sheath's (strength, alpha)
TRAIL_CORE_R = 0.5
TRAIL_CORE_K = 5.5
TRAIL_SHEATH_R = 2.2
TRAIL_SHEATH = (1.0, 0.85)
EPOXY_OPAQUE = (148.5, 150.5, 1.0)   # REVIEW4 item 7: (from, to, amount) the curing bead turns non-transmissive (milky):
                                     # its alpha was sampled per path (grain the denoiser never touches, std 5.2/255 at
                                     # 64 spp); opaque it is deterministic (1.2). The core spots sit in front of it
EPOXY_OPAQUE_COLOR = (0.18, 0.21, 0.23)   # body colour of the opaque cured bead: a satin mid tone (lit, it reads pale
                                          # grey) so the 8 core spots in front of it read on both pages (white did not)
SPOT_LIFT = (0.35, 147.0, 149.0)   # REVIEW4 item 7: core spots lifted toward the camera (mm, from, to) over the bead
SPOT_ALPHA = 1.0          # alpha scale of the core spots (REVIEW4 item 1 check: kept; at 131 the spots are +24 luma over the
                          # grey fibre rods behind them on #f3f5f9, +110 on #080b13; a two-tone cyan halo lost that luma contrast)
LOOP_CORE_K = 4.0         # the dither loop is thinner (a third of the trail): a darker core and a wider, denser sheath
LOOP_SHEATH_R = 2.6
LOOP_SHEATH = (0.9, 0.9)


def spot_radius(c, fw, g, flare):
    """Core-spot radius (mm): 0.6 % (c = 0) -> 1.8 % (c = 1) of the frame width, smaller when the gap
    closes, x 2.5 during the hit flare (x 3 merged the 8 spots into one bar that hid the spiral trail)."""
    return fw * (0.006 + 0.012 * c) * math.sqrt(g / 0.30) * (1.0 + 1.5 * flare)


class MicroShot(C.Shot):
    exposure = 0.0

    def __init__(self, coll):
        super().__init__(coll)
        self.coll = coll
        root = C.new_empty('Micro_root', coll)
        root.scale = (U, U, U)
        self.root = root
        self.mats = []
        mk = self._m
        # REVIEW3 item 1: the needle's axis fade lives in a world-fixed frame at the dispense point (X along the
        # needle axis), so the needle slides in / out along its own length through its fade
        a, e = math.radians(NEEDLE_AZ), math.radians(NEEDLE_EL)
        self.nd = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
        self.needle_ref = C.new_empty('needle_ref', coll, parent=root)
        self.needle_ref.rotation_mode = 'QUATERNION'
        self.needle_ref.rotation_quaternion = self.nd.to_track_quat('X', 'Z')
        self.needle_ref.location = (0.09, NEEDLE_Y, 0.20)
        silicon = mk(mat_silicon('Micro silicon'))
        ceramic = mk(C.mat_pbr('Micro ceramic', (0.17, 0.17, 0.165), rough=0.55))
        gaas = mk(C.mat_pbr('Micro GaAs', (0.05, 0.05, 0.06), metal=0.5, rough=0.2))
        gold = mk(C.mat_pbr('Micro gold', (0.95, 0.70, 0.36), metal=1.0, rough=0.22))
        # REVIEW4 item 5: the FAU glass is treated like the S9 plate: a near-clear body (alpha <= 0.08, light so it never
        # greys the light page) whose form is carried by thin bright edge lines (fau_edges below)
        glass = mk(C.mat_ill_glass('Micro FAU glass', body=FAU_GLASS[0], base_alpha=FAU_GLASS[1], rim_alpha=FAU_GLASS[2],
                                   base_emit=FAU_GLASS[3], rim_emit=FAU_GLASS[4]), soft=True)
        fibre_m = mk(C.mat_ill_glass('Micro fibre', body=(0.62, 0.80, 0.86), base_alpha=0.16, rim_alpha=0.70, base_emit=0.12,
                                     rim_emit=0.85), soft=True)
        ribbon = mk(C.mat_pbr('Micro ribbon', (0.45, 0.55, 0.62), rough=0.4))
        self.m_steel = steel = mk(mat_fade_alpha(mat_needle('Micro needle steel'), axis_a=NEEDLE_FADE[0], axis_b=NEEDLE_FADE[1],
                                  ref=self.needle_ref, axis_holdout=True), box=False)
        self.m_bore = bore = mk(mat_fade_alpha(C.mat_pbr('Micro needle bore', (0.006, 0.006, 0.007), rough=0.7), axis_a=NEEDLE_FADE[0],
                                 axis_b=NEEDLE_FADE[1], ref=self.needle_ref, axis_holdout=True), box=False)
        self.m_sleeve = []
        self.m_ferrule = []
        self.m_wg = mk(mat_wg('Micro waveguide light'), soft=True)
        self.m_laser = mk(C.mat_pbr('Micro laser pad', (0.62, 0.42, 0.20), metal=1.0, rough=0.35, emission=(1.0, 0.55, 0.25), strength=0.0))
        self.m_laser_glow = mk(C.mat_glow('Micro laser glow', core=(1.0, 0.85, 0.6), halo=(0.95, 0.40, 0.08), strength=5.0), soft=True)
        self.m_beam = mk(mat_beam('Micro beam halo', core=(0.45, 0.90, 1.0), strength=5.0, face_pow=2.2, along_k=0.45), soft=True)
        self.m_thread = mk(mat_thread('Micro beam thread'), soft=True)
        self.m_wash = mk(mat_radial_disc('Micro wash', HALO, 2.0, 0.15), soft=True)
        self.m_core = []
        self.m_spot = []
        # REVIEW4 item 1: the spiral trail and the dither loop are TWO-TONE (like the other glows): a thin bright core
        # inside a saturated cyan sheath (HALO at strength ~1, alpha 0.85, so AgX keeps the hue: ~#38c9df on both pages).
        # The old single line (strength 5.5) saturated to cyan-white and vanished over the FAU glass on #f3f5f9.
        self.m_trail = mk(C.mat_line('Micro spiral trail', (0.03, 0.55, 0.78), TRAIL_CORE_K), soft=True)
        C.set_ctrl(self.m_trail, 'CTRL_tail', 0.0)
        self.m_trail_sh = mk(C.mat_line('Micro spiral sheath', HALO, TRAIL_SHEATH[0], alpha=TRAIL_SHEATH[1]), soft=True)
        C.set_ctrl(self.m_trail_sh, 'CTRL_tail', 0.0)
        self.m_loop = mk(C.mat_line('Micro dither trail', (0.03, 0.55, 0.78), LOOP_CORE_K), soft=True)
        C.set_ctrl(self.m_loop, 'CTRL_tail', 0.0)
        self.m_loop_sh = mk(C.mat_line('Micro dither sheath', HALO, LOOP_SHEATH[0], alpha=LOOP_SHEATH[1]), soft=True)
        C.set_ctrl(self.m_loop_sh, 'CTRL_tail', 0.0)
        self.m_epoxy = mk(mat_epoxy('Micro epoxy'), soft=True)
        self.m_uvdisc = mk(C.mat_glow('Micro UV tip', core=UV_CORE, halo=UV_HALO, strength=7.0, power=1.6), soft=True, box=False)
        self.m_uvcone = mk(mat_beam('Micro UV cone', core=UV_CORE, halo=UV_HALO, strength=2.2, face_pow=1.6), soft=True, box=False)

        # ---- chip: silicon die, ceramic submount, laser die, waveguide cores
        mbox('pic_si', (-3.4, -1.7, -0.73), (0.0, 1.7, -0.008), silicon, coll, root, bevel=0.008)
        # REVIEW3: the submount shares the die footprint (its front face is flush with the die's, so an axis fade never
        # leaves one of the two faces half transparent) and is 0.3 thick
        mbox('submount', (-3.4, -1.7, -1.03), (-0.06, 1.7, -0.73), ceramic, coll, root, bevel=0.02)
        lx = -1.55
        mbox('laser', (lx - 0.3, -0.15, 0.02), (lx + 0.3, 0.15, 0.14), gaas, coll, root, bevel=0.01)
        self.laser_pad = mbox('laser_pad', (lx - 0.25, -0.11, 0.14), (lx + 0.25, 0.11, 0.155), self.m_laser, coll, root)
        mbox('chip_pad', (-2.6, -0.5, 0.02), (-2.3, -0.2, 0.03), gold, coll, root)
        wire = [Vector((lx - 0.1, 0.0, 0.155)), Vector((lx - 0.4, -0.1, 0.42)), Vector((-2.35, -0.3, 0.32)), Vector((-2.45, -0.35, 0.03))]
        ob, _ = C.sweep_tube('bond_wire', coll, wire, 0.012, gold, seg=8, n_per=8)
        ob.parent = root
        self.laser_glow = uv_sphere('laser_glow', coll, self.m_laser_glow, root, 1.0)
        self.laser_glow.location = (lx + 0.32, 0.0, 0.0)
        bm = bmesh.new()
        for y in YS:
            pts = [Vector((lx + 0.3, 0.0, 0.0)), Vector((lx + 0.42, y * 0.25, 0.0)), Vector((lx + 0.68, y * 0.9, 0.0)),
                   Vector((lx + 0.9, y, 0.0)), Vector((0.0, y, 0.0))]
            path = C.catmull(pts, 10)
            sub = C.tube_bm(path, 0.0075, seg=6)
            me = bpy.data.meshes.new('tmp')
            sub.to_mesh(me)
            sub.free()
            bm.from_mesh(me)
            bpy.data.meshes.remove(me)
        self.wg = C._bm_object('waveguides', bm, self.m_wg, coll)
        self.wg.parent = root
        # exit beams (chip-fixed), facet -> FAU face: a fine bright thread + a narrow low-alpha halo cone
        self.beams, self.threads = [], []
        for i, y in enumerate(YS):
            b = cone_x('beam%d' % i, coll, self.m_beam, root, 1.0, 0.010, 0.010 + math.tan(BEAM_HALF) * 1.0, seg=20)
            b.location = (0.0, y, 0.0)
            self.beams.append(b)
            th = C.cyl('beam_thread%d' % i, 0.0042, 1.0, (0.0, 0.0, 0.0), 'X', self.m_thread, coll, verts=8)
            for v in th.data.vertices:
                v.co.x += 0.5
            th.parent = root
            th.location = (0.0, y, 0.0)
            self.threads.append(th)
        # S4 wash discs on the end face (world-fixed at the beam hits)
        self.wash = []
        for i, y in enumerate(YS):
            bm = bmesh.new()
            bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=0.45)
            bmesh.ops.rotate(bm, verts=bm.verts, cent=(0, 0, 0), matrix=Matrix.Rotation(math.radians(90), 3, 'Y'))
            ob = C._bm_object('wash%d' % i, bm, self.m_wash, coll)
            ob.parent = root
            ob.location = (0.3, y, 0.0)
            ob.visible_shadow = False
            self.wash.append(ob)

        # ---- FAU (frame origin at the end-face centre)
        self.fau = C.parent_keep(C.new_empty('fau_e', coll), root)
        fau_block('fau_sub', coll, glass, self.fau, FAU_L, -0.9625, -0.0625)
        fau_block('fau_lid', coll, glass, self.fau, LID_L, 0.0625, 0.6125)
        # REVIEW4 item 5: thin bright edge lines on the lid and the substrate (#8ce6ed-ish), faded by the same box fade
        self.m_fau_edge = mk(C.mat_line('Micro FAU edge', FAU_EDGE[0], FAU_EDGE[1], alpha=FAU_EDGE[2]), soft=True)
        bm = bmesh.new()
        for ln, za, zb in ((LID_L, 0.0625, 0.6125), (FAU_L, -0.9625, -0.0625)):
            for p0, p1 in fau_block_edges(ln, za, zb):
                rod_bm(bm, p0, p1, FAU_EDGE_R)
        eo = C._bm_object('fau_edges', bm, self.m_fau_edge, coll)
        eo.parent = self.fau
        C.emitter_only(eo)
        self.spots = []
        for i, y in enumerate(YS):
            fb = C.cyl('fibre%d' % i, 0.0625, FAU_L + 0.8 - 0.005, (0.0, 0.0, 0.0), 'X', fibre_m, coll, verts=24, parent=self.fau)
            for v in fb.data.vertices:
                v.co.x += (FAU_L + 0.8) / 2 + 0.0025
            fb.location = (0.0, y, 0.0)
            mc = mk(mat_core_line('Micro core line %d' % i), soft=True)
            self.m_core.append(mc)
            cl = C.cyl('core_line%d' % i, 0.02, 4.0, (0.0, 0.0, 0.0), 'X', mc, coll, verts=12, parent=self.fau)
            for v in cl.data.vertices:
                v.co.x += 2.0 + 0.004
            cl.location = (0.0, y, 0.0)
            # received light at the core: camera-facing gaussian spot (white core + saturated cyan halo)
            ms = mk(C.mat_glow_gauss('Micro core spot %d' % i, core=CORE, halo=HALO, strength=12.0, sigma=0.45, core_sigma=0.20,
                                     alpha=SPOT_ALPHA), soft=True)
            self.m_spot.append(ms)
            sp = uv_sphere('core_spot%d' % i, coll, ms, self.fau, 1.0, seg=24)
            sp.location = (-0.004, y, 0.0)
            self.spots.append(sp)
        path = [Vector((FAU_L + 0.6, 0, 0)), Vector((FAU_L + 2.0, 0, 0.05)), Vector((FAU_L + 4.5, 0, 0.4))]
        rb = C.ribbon_bm(C.catmull(path, 8), 2.2, normal=(0, 0, 1))
        rob = C._bm_object('fau_ribbon', rb, ribbon, coll)
        sol = rob.modifiers.new('thick', 'SOLIDIFY')
        sol.thickness = 0.3
        rob.parent = self.fau

        # ---- trails (rebuilt per frame)
        self.trail = C._bm_object('spiral_trail', bmesh.new(), self.m_trail, coll)
        self.trail.parent = root
        self.trail.visible_shadow = False
        self.loop = C._bm_object('dither_trail', bmesh.new(), self.m_loop, coll)
        self.loop.parent = root
        self.loop.visible_shadow = False
        self.trail_sh = C._bm_object('spiral_trail_sheath', bmesh.new(), self.m_trail_sh, coll)
        self.trail_sh.parent = root
        self.trail_sh.visible_shadow = False
        self.loop_sh = C._bm_object('dither_trail_sheath', bmesh.new(), self.m_loop_sh, coll)
        self.loop_sh.parent = root
        self.loop_sh.visible_shadow = False

        # ---- dispensing needle (front-right-upper side), drop, bead
        self.needle = C.parent_keep(C.new_empty('needle_e', coll), root)
        nt_ = C.tube_mesh('needle', 0.155, 0.08, 4.0, coll, steel, seg=40, axis='X', mat_inner=bore)
        self.needle.rotation_mode = 'QUATERNION'
        self.needle.rotation_quaternion = self.nd.to_track_quat('X', 'Z')
        # bevelled tip: the cut plane tilts NEEDLE_BEVEL deg toward the S7 camera (seen at f141), so the end face
        # (thin steel ring around the dark bore) faces the camera instead of the chip
        rq = self.needle.rotation_quaternion
        cam_dir = self._cam_dir(141)
        rl = rq.inverted() @ cam_dir
        rad = Vector((0.0, rl.y, rl.z)).normalized()
        tb = math.tan(math.radians(NEEDLE_BEVEL))
        for v in nt_.data.vertices:
            x = v.co.x + 2.0                    # tip at local x = 0, body along +X
            if x < 0.01:
                x = (0.155 + v.co.y * rad.y + v.co.z * rad.z) * tb
            v.co.x = x
        nt_.parent = self.needle
        C.cyl('needle_bore_cap', 0.081, 0.004, (0.42, 0, 0), 'X', bore, coll, verts=20, parent=self.needle)
        # needle catch light: a narrow strip light linked to the needle only (reads light grey on both pages)
        self.needle_light = C.area_light('MICRO_needle_strip', coll, (0, 0, 0), (0, 0, -1), 0.2 * U, 4.0 * U, 0.0,
                                         (1.0, 0.99, 0.97), spread=60)
        self.m_drop = mk(mat_drop('Micro glue drop'), soft=True, box=False)
        self.drop = uv_sphere('glue_drop', coll, self.m_drop, root, 1.0, seg=32)
        self.drop.visible_shadow = False
        self.bead = C._bm_object('glue_bead', bmesh.new(), self.m_epoxy, coll)
        self.bead.parent = root
        self.bead.visible_shadow = False

        # ---- UV light guides: three small heads behind / above the joint, different depths (not a ring)
        self.uv_dirs, self.uv_tips, self.uv_cones = [], [], []
        for k, (az, el, dist) in enumerate(UV_HEADS):
            a, e = math.radians(az), math.radians(el)
            d = Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))
            self.uv_dirs.append((d, dist))
            ee = C.parent_keep(C.new_empty('uv_e%d' % k, coll), root)
            ee.rotation_mode = 'QUATERNION'
            ee.rotation_quaternion = d.to_track_quat('X', 'Z')
            # a WORLD-FIXED axis fade from the head's rest tip (X along the head axis) ends the sleeve softly (never at
            # the frame edge). REVIEW4 item 4: the head no longer slides through it (its tip face showed as a floating
            # disc); it appears in place with a HOLDOUT time fade (UV_IN, _uv) and leaves in the micro -> module dissolve
            rf = C.new_empty('uv_ref%d' % k, coll, parent=root)
            rf.rotation_mode = 'QUATERNION'
            rf.rotation_quaternion = d.to_track_quat('X', 'Z')
            rf.location = Vector((0.09, 0.0, 0.08)) + d * dist
            ms = mk(mat_fade_alpha(C.mat_pbr('Micro UV sleeve %d' % k, UV_SLEEVE, metal=0.5, rough=0.40),
                                   axis_a=UV_FADE[0], axis_b=UV_FADE[1], ref=rf, axis_holdout=True), box=False)
            mf = mk(mat_fade_alpha(C.mat_pbr('Micro UV ferrule %d' % k, (0.50, 0.52, 0.55), metal=0.8, rough=0.32),
                                   axis_a=UV_FADE[0], axis_b=UV_FADE[1], ref=rf, axis_holdout=True), box=False)
            self.m_sleeve.append(ms)
            self.m_ferrule.append(mf)
            C.cyl('uv_sleeve%d' % k, UV_R, 1.8, (UV_FER + 0.9, 0, 0), 'X', ms, coll, verts=40, parent=ee, bevel=0.03)
            C.cyl('uv_ferrule%d' % k, UV_R * 0.82, UV_FER, (UV_FER / 2, 0, 0), 'X', mf, coll, verts=32, parent=ee, bevel=0.02)
            tip = C.cyl('uv_tip%d' % k, UV_R * 0.62, 0.02, (-0.012, 0, 0), 'X', self.m_uvdisc, coll, verts=32, parent=ee)
            tip.visible_shadow = False
            cn = cone_x('uv_cone%d' % k, coll, self.m_uvcone, ee, 1.0, UV_R * 0.62, 0.14)
            cn.rotation_euler = (0, 0, math.pi)          # points from the tip toward the joint (-X local)
            self.uv_tips.append(ee)
            self.uv_cones.append(cn)
        self.uv_light = C.point_light('MICRO_uv_pool', coll, (0.1 * U, -0.3 * U, 0.6 * U), 0.0, UV_HALO, radius=0.3 * U)

        # ---- lights, camera, object-axis fades
        self.rig = C.studio_rig(coll, (0, 0, 0), 26.0, k=0.40, prefix='MICRO_', rot_z=-30.0, rim_k=0.7, back_k=0.35)
        # light-link the needle strip to the needle only, and keep it off everything else
        only = bpy.data.collections.new('MICRO_needle_only')
        for ob in [nt_, self.drop]:
            only.objects.link(ob)
        self.needle_light.light_linking.receiver_collection = only
        self.cam = C.new_camera('Cam_micro', coll, LENS)
        self.cam.data.clip_start = 2.0
        self.cam.data.clip_end = 2000.0
        # REVIEW3 item 1: no screen-space patch (it read as a dark oval porthole on the light page). The chip, its
        # submount, the FAU, its fibres and ribbon float on the transparent page; one box fade in the chip frame
        # (root, mm), solved per frame (_fit_fades), fades the chip back (-X), the FAU / fibres (+X) and, only when
        # the zoom needs it, both lateral ends (+-Y) along their own axes. HOLDOUT on opaque parts, transparent on
        # glass and glows. The needle and the UV heads keep their own axis fades.
        self.mask = C.box_fade_group('FADE_micro', root)
        # final audit ("fibre array blinks with the spiral"): the FAU (lid / substrate glass, edge lines, fibre rods,
        # core lines, end-face spots, ribbon: everything parented to fau_e) has its OWN box fade, the same bounds as
        # the chip's except that its Z0 band moves with the FAU's spiral / dither offset (_fit_fades, fau_z0_shift).
        # With the shared fade the chip-fixed Z0 band cut the lower half of the FAU away whenever the spiral moved
        # it down (dz < 0): the rods vanished on 99-100 and 104-106
        self.mask_fau = C.box_fade_group('FADE_micro_fau', root)
        fau_mats = {m.name for m in [glass, fibre_m, ribbon, self.m_fau_edge] + self.m_core + self.m_spot}
        for m, soft, box in self.mats:
            if box:
                C.apply_mask(m, self.mask_fau if m.name in fau_mats else self.mask, holdout=not soft)
            # REVIEW1 item 15: glows never light the scene, and keeping them out of the light tree makes
            # frames with per-frame emissive meshes (trails, bead) independent of the process' memory order
            m.cycles.emission_sampling = 'NONE'
        self._build_fades()
        for ob in coll.objects:
            if ob.type == 'MESH' and any(k in ob.name for k in ('glow', 'spot', 'beam', 'wash', 'trail', 'uv_tip', 'uv_cone', 'waveguides', 'core_line')):
                C.emitter_only(ob)

    def _cam_dir(self, f):
        """Unit vector from the joint toward the camera at frame f (mm space)."""
        az, el, fw = self.camera(f)
        a, e = math.radians(az), math.radians(el)
        return Vector((math.sin(a) * math.cos(e), -math.cos(a) * math.cos(e), math.sin(e)))

    def _m(self, mat, soft=False, box=True):
        self.mats.append((mat, soft, box))
        return mat

    def _build_fades(self):
        """REVIEW3 item 1: the box-fade bounds as a smooth function of the frame (C.FadeFit over the camera path)."""
        faces = []
        # die + submount (top, back, front and rear sides; the facet face and the bottom are never seen)
        faces += C.box_faces((-3.4, -1.7, -1.03), (0.0, 1.7, 0.0), skip=('+x', '-z'))
        faces += C.box_faces((-2.6, -0.5, 0.0), (-1.25, 0.2, 0.42), skip=('-z',))          # laser, pad, bond wire
        # FAU: the lid / substrate (its end face only above the chip top: below it the chip hides it)
        faces += [f_ for f_ in C.box_faces((0.0, -1.4, -0.96), (4.2, 1.4, 0.61), skip=('-x', '-z'))]
        faces += [((0.0, -1.4, -0.10), (0.0, 1.4, 0.61), (-1.0, 0.0, 0.0))]
        faces += C.box_faces((4.2, -1.1, -0.10), (8.7, 1.1, 0.45), skip=('-x', '-z'))          # fibres + ribbon
        # inner box: all eight channels and a little of the chip / FAU on either side of the facet; then the chip
        # back and the FAU / fibres grow first, the lateral ends last
        # Z0 (REVIEW3 item 3): the side faces of the die / submount / FAU fade from BELOW (a gradient down the face)
        # before a lateral bound would have to drop a whole face, so no face is ever a uniformly translucent slab
        search = {'X0': (-0.3, -3.4 - 0.9), 'X1': (0.4, 8.7 + 1.6), 'Z0': (-0.3, -1.6), 'Y0': (-1.3, -1.7 - 0.6),
                  'Y1': (1.3, 1.7 + 0.6)}
        fit = C.FadeFit(faces, search, safe=FADE_SAFE, scale=U, inset=FADE_INSET)

        def place(f):
            fw = self._place_cam(f)
            wz = FADE_W[3] * fw
            fit.search['Z0'] = (-(wz + 0.03), -1.03 - wz)       # never touches the chip top (z = 0)
            if DIE_SWEEP[0] < f < DIE_SWEEP[-1]:
                # REVIEW4 item 2: during the S4 -> S5 swing Z0 is driven by TIME (_z0_sweep); the solver sees it as
                # fixed, so Y0 only cuts the die's front face if the part the sweep has left would not fit
                z = self._z0_sweep(f, wz, -1.03 - wz)
                fit.search['Z0'] = (z, z)
            return self.cam, {'X0': FADE_W[0] * fw, 'X1': FADE_W[1] * fw, 'Y0': FADE_W[2] * fw, 'Y1': FADE_W[2] * fw,
                              'Z0': wz}
        self.fade_tab = fit.table(place, 76.0, 162.0)

    @staticmethod
    def _z0_sweep(f, wz, z_lo):
        """REVIEW4 item 2: the Z0 'eat from below' sweep of the die's front face and submount as a function of TIME
        (DIE_SWEEP), from z_lo (whole submount) to just under the chip top."""
        # piecewise linear in time: the band first crosses the submount slowly (DIE_SWEEP[0] -> [1]: no part drops
        # by more than ~1/3 of its area per frame), then the die's front face (DIE_SWEEP[1] -> [2]); the band
        # entering / leaving the faces eases the visible change by itself
        z_in = -(wz + 0.03)
        z_mid = -0.73 - wz / 2.0                 # alpha 0.5 at the submount top: the submount has sunk
        a, m, b = DIE_SWEEP
        if f <= m:
            return C.lerp(z_lo, z_mid, C.lin(f, a, m))
        return C.lerp(z_mid, z_in, C.lin(f, m, b))

    def _fit_fades(self, f, fw):
        """Per-frame bounds of the box fade from the smoothed table; fade widths follow the frame width."""
        b = C.table_at(self.fade_tab, f)
        wx0, wx1, wy, wz = FADE_W[0] * fw, FADE_W[1] * fw, FADE_W[2] * fw, FADE_W[3] * fw
        z0_in = -(wz + 0.03)
        # REVIEW4 item 2 (was: the sweep slaved to how fast the solved Y bound tightened, 2 frames at 90-92): the die's
        # front face (y = -1.7, perpendicular to the Y fade) and the submount sink into a soft lower edge driven by
        # time over DIE_SWEEP (81-90.2, in the S4 hold); the face stays opaque in Y meanwhile, and only the thin top strip the sweep
        # leaves follows the solved Y bound, over DIE_STRIP (89.2-92.2)
        yf = -1.7
        # (the solver keeps Z0 at its outer bound, -1.03 - wz, before the sweep: the whole submount; its smoothed table
        # value is not used, since the time-driven sweep is fed back into the solver and would be smoothed twice)
        z0 = self._z0_sweep(f, wz, -1.03 - wz)
        y_hold = min(b['Y0'], yf - wy)
        y0 = C.lerp(y_hold, b['Y0'], C.ramp(f, *DIE_STRIP))
        C.set_mask(self.mask, X0=b['X0'], X0W=wx0, X1=b['X1'], X1W=wx1, Y0=y0, Y0W=wy, Y1=b['Y1'], Y1W=wy,
                   Z0=z0, Z0W=wz)
        # the FAU's own fade: same bounds, its Z0 band rides with the FAU (fau_z0_shift = 0 outside 93-131)
        C.set_mask(self.mask_fau, X0=b['X0'], X0W=wx0, X1=b['X1'], X1W=wx1, Y0=y0, Y0W=wy, Y1=b['Y1'], Y1W=wy,
                   Z0=z0 + fau_z0_shift(f), Z0W=wz)
        self.fade_bounds = b

    def _place_cam(self, f):
        g = fau_state(f)[0]
        az, el, fw = self.camera(f)
        J = Vector((g / 2.0, 0.0, 0.0))
        tgt = J + Vector((0.0, 0.0, CAM_TZ * (1 - C.ramp(f, *TZ_RAMP))))
        if f > 132:
            tgt = J + Vector((0.0, -0.1, 0.22)) * C.ramp(f, 132, 141)
        C.place_camera(self.cam, tgt * U, az, el, fw * U * LENS / 36.0, LENS)
        return fw

    # -------------------------------------------------------------- per frame
    def camera(self, f):
        keys = [(76, -14.0, 19.0, 6.3), (SWING[0], -20.0, S4_EL, 6.0), (SWING[1], -55.0, 28.0, 4.4)] + CAM[3:]
        if f <= keys[0][0]:
            a = keys[0]
            st = (a[1], a[2], a[3])
        elif f >= keys[-1][0]:
            a = keys[-1]
            st = (a[1], a[2], a[3])
        else:
            for ka, kb in zip(keys, keys[1:]):
                if ka[0] <= f <= kb[0]:
                    t = C.ramp(f, ka[0], kb[0])
                    st = (C.lerp(ka[1], kb[1], t), C.lerp(ka[2], kb[2], t),
                          math.exp(C.lerp(math.log(ka[3]), math.log(kb[3]), t)))
                    break
        return st

    def apply(self, f):
        U_ = U
        g, dy, dz, thz, thy = fau_state(f)
        fw = self._place_cam(f)
        self._fit_fades(f, fw)

        # FAU pose (rigid)
        self.fau.matrix_basis = fau_matrix(g, dy, dz, thz, thy)

        # laser + light front
        lz = C.ramp(f, 80, 82)
        self.m_laser.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 0.35 * lz
        C.set_ctrl(self.m_laser_glow, 'CTRL_level', 0.8 * lz)
        self.laser_glow.scale = (0.06, 0.06, 0.06)
        front = C.lerp(-1.4, 0.15, C.ramp(f, 81, 86)) if f >= 81 else -3.0
        C.set_ctrl(self.m_wg, 'CTRL_front', front * U_)
        C.set_ctrl(self.m_wg, 'CTRL_level', lz * 0.6 + 0.4 * C.ramp(f, 81, 82))
        # exit beams: thin threads + low-alpha halo cones, facet -> FAU face
        bl = light_on(f)
        for b in self.beams:
            b.scale = (max(g, 0.05), 1.0, 1.0)
        for th in self.threads:
            th.scale = (max(g - 0.006, 0.05), 1.0, 1.0)
        C.set_ctrl(self.m_beam, 'CTRL_level', 0.30 * bl)
        C.set_ctrl(self.m_beam, 'CTRL_len', 1.0)
        C.set_ctrl(self.m_thread, 'CTRL_level', bl)
        C.set_ctrl(self.m_thread, 'CTRL_len', 1.0)

        # received light: per channel c_i drives the core spot (size + level) and the fibre core line
        ps, cs = received(f)
        flare = C.bump(f, 107.3, 108.2, 108.9, 110.6)
        for i, (p, c) in enumerate(zip(ps, cs)):
            pe = C.clamp01(p) ** 0.6
            lv = bl * C.clamp01(pe * (1.0 + 2.5 * flare))
            rad = spot_radius(c, fw, g, flare)
            self.spots[i].scale = (rad * 2.0,) * 3
            self.spots[i].hide_render = lv < 0.004
            C.set_ctrl(self.m_spot[i], 'CTRL_level', lv)
            C.set_ctrl(self.m_core[i], 'CTRL_level', bl * C.clamp01(pe * (1.0 + 1.5 * flare)))
            C.set_ctrl(self.m_core[i], 'CTRL_len', 1.2 + 2.8 * C.clamp01(p * (1.0 + 0.8 * flare)))
        # REVIEW4 item 7: the cured bead is opaque from 150.5, so from 147 the (camera-facing) core spots move toward the
        # camera along their own line of sight (same screen position and size) and stay in front of it
        lift = SPOT_LIFT[0] * C.ramp(f, SPOT_LIFT[1], SPOT_LIFT[2])
        M = self.fau.matrix_basis.copy()
        Minv = M.inverted()
        cam_mm = Vector(self.cam.location) / U_
        for i, y in enumerate(YS):
            pl = Vector((-0.004, y, 0.0))
            if lift > 0.0:
                pw = M @ pl
                pl = Minv @ (pw + (cam_mm - pw).normalized() * lift)
            self.spots[i].location = pl
            self.spots[i].visible_glossy = lift <= 0.0       # lifted, they would mirror in the polished chip top
        # S4 wash: off-core light where the beams hit the end face
        wl = 0.15 * C.ramp(f, 86, 89) * (1 - C.ramp(f, 92, 96))
        for i, ob in enumerate(self.wash):
            ob.location = (g + 0.004, YS[i], 0.0)
        C.set_ctrl(self.m_wash, 'CTRL_level', wl * 4.0)

        self._trail(f, g)
        self._loop(f, g)
        self._glue(f, g)
        self._uv(f, g)

    @staticmethod
    def _trail_bm(pts, us, r_tube, r_head=0.0, seg=8):
        """Tube along the trail points (UV.x = per-point alpha) + an optional head sphere at the last point (UV.x 1)."""
        bm = tube_u_bm(pts, us, r_tube, seg=seg)
        if r_head > 0.0:
            bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=r_head, matrix=Matrix.Translation(pts[-1]))
            uvl = bm.loops.layers.uv.active
            for f_ in bm.faces:
                f_.smooth = True
                for lp in f_.loops:
                    if lp[uvl].uv.x == 0.0 and (lp.vert.co - pts[-1]).length < r_head * 1.1:
                        lp[uvl].uv = (1.0, 0.0)
        return bm

    def _trail(self, f, g):
        lvl = C.ramp(f, 96, 97) * (1 - C.ramp(f, 110, 116))
        if f < 96 or lvl <= 0.0:
            C.set_mesh(self.trail, bmesh.new())
            C.set_mesh(self.trail_sh, bmesh.new())
            return
        tau_now = sp_tau(min(f, 107.5))
        n = 260
        pts, us = [], []
        _, phi_now = sp_pos(tau_now)
        for k in range(n + 1):
            tau = tau_now * k / n
            (py, pz), phi = sp_pos(tau)
            pts.append(Vector((g - 0.012, Y_REF + py, pz)))
            age = (phi_now - phi) / (2 * math.pi)        # turns behind the head
            # REVIEW2 item 10: once the scan stops (hit at 107.5) the older turns fade fast: ~1.5 turns kept at 108,
            # none by 112, so the leftover rings never read as a target symbol
            keep = 1.0e3 if f < 107.0 else 1.6 * (1.0 - C.ramp(f, 108.0, 112.0)) + 2.6 * (1.0 - C.ramp(f, 107.0, 108.0))
            tail = C.clamp01((keep - age) / 0.5)
            us.append(max(0.35, 1.0 - 0.65 * C.clamp01(age / 1.5)) * tail)
        fw = self.camera(f)[2]
        # REVIEW4 item 1: thin core (0.5x the old radius) + sheath (2.2x the core) along the same path, same alpha ramp
        rc, rh = 0.0085 * fw / 2.0 * TRAIL_CORE_R, 0.0055 * fw * TRAIL_CORE_R
        C.set_mesh(self.trail, self._trail_bm(pts, us, rc, rh, seg=8))
        C.set_mesh(self.trail_sh, self._trail_bm(pts, us, rc * TRAIL_SHEATH_R, rh * TRAIL_SHEATH_R, seg=10))
        C.set_ctrl(self.m_trail, 'CTRL_level', lvl)
        C.set_ctrl(self.m_trail_sh, 'CTRL_level', lvl)

    def _loop(self, f, g):
        """S6: the path of the reference core over the last 4 frames (one dither revolution)."""
        lvl = C.ramp(f, 116, 118) * (1 - C.ramp(f, 127, 130))
        if lvl <= 0.0 or f < 116:
            C.set_mesh(self.loop, bmesh.new())
            C.set_mesh(self.loop_sh, bmesh.new())
            return
        pts, us = [], []
        n = 72
        for k in range(n + 1):
            t = f - 4.0 + 4.0 * k / n
            if t < 116:
                continue
            py, pz = fau_offset(t)
            pts.append(Vector((g - 0.014, Y_REF + py, pz)))
            us.append(0.15 + 0.85 * (k / n) ** 1.3)
        if len(pts) < 3:
            C.set_mesh(self.loop, bmesh.new())
            C.set_mesh(self.loop_sh, bmesh.new())
            return
        fw = self.camera(f)[2]
        rc = 0.0025 * fw * TRAIL_CORE_R
        C.set_mesh(self.loop, tube_u_bm(pts, us, rc, seg=8))
        C.set_mesh(self.loop_sh, tube_u_bm(pts, us, rc * LOOP_SHEATH_R, seg=10))
        C.set_ctrl(self.m_loop, 'CTRL_level', lvl)
        C.set_ctrl(self.m_loop_sh, 'CTRL_level', lvl)

    def _glue(self, f, g):
        # needle tip at the front end of the joint; in 137-141 along its axis, out 144-148
        tip = Vector((g / 2.0, NEEDLE_Y, 0.20))
        out = (1 - C.ramp(f, 137, 141)) + C.ramp(f, 144, 148)
        # REVIEW4 item 3: travel 4.0 -> NEEDLE_TRAVEL (just past the fade end): the tip crosses the 1.37-2.07 band over
        # ~137.4-138.7 and slides ~1.2 mm more to 141 (out: fades from ~146.3, gone by ~147.6), no pop
        self.needle.location = tip + self.nd * (0.12 + NEEDLE_TRAVEL * out)
        vis = 136 <= f <= 149
        self.needle.hide_render = not vis
        # REVIEW4 item 3: while only the tip ring is inside the axis fade band (138 in, 147 out) it would float as a
        # faint ring (alpha <= 0.12): a short HOLDOUT time fade hides that last / first sliver
        ta = C.ramp(f, NEEDLE_TIME[0], NEEDLE_TIME[1]) * (1.0 - C.ramp(f, NEEDLE_TIME[2], NEEDLE_TIME[3]))
        for m in (self.m_steel, self.m_bore):
            C.set_ctrl(m, 'CTRL_alpha', ta)
        for ch in self.needle.children:
            ch.hide_render = not vis
        # catch light along the needle (light-linked): a long narrow strip beside / above it, facing it
        side = self.nd.cross(Vector((0, 0, 1))).normalized()
        off = side * 1.0 + Vector((0, 0, 0.9))
        mid = self.needle.location + self.nd * 1.6
        zax = off.normalized()                                  # the light's +Z points away from the needle
        yax = (self.nd - zax * self.nd.dot(zax)).normalized()   # long side along the needle
        xax = yax.cross(zax)
        R = Matrix((xax, yax, zax)).transposed()
        self.needle_light.rotation_mode = 'QUATERNION'
        self.needle_light.rotation_quaternion = R.to_quaternion()
        self.needle_light.location = (mid + off) * U
        self.needle_light.data.energy = 9.0 if vis else 0.0
        # drop: grows at the tip 140.5-142.5 (d 0.45), touches the junction and merges into the bead 143-145.5
        dr = 0.225 * C.ramp(f, 140.5, 142.5) * (1 - C.ramp(f, 143.0, 145.5))
        dpos = tip + self.nd * 0.12 + Vector((0, 0, -dr * 0.55))
        self.drop.location = dpos
        self.drop.scale = (max(dr, 1e-4),) * 3
        self.drop.hide_render = dr < 1e-3
        # bead wicks along the gap front -> back 142.5-147.5
        fill = C.ramp(f, 142.5, 147.5)
        if fill <= 0.002:
            C.set_mesh(self.bead, bmesh.new())
        else:
            C.set_mesh(self.bead, bead_bm(g, fill, NEEDLE_Y))
        cure = C.ramp(f, 149, 156)
        C.set_ctrl(self.m_epoxy, 'CTRL_cure', cure)
        C.set_ctrl(self.m_epoxy, 'CTRL_opaque', EPOXY_OPAQUE[2] * C.ramp(f, EPOXY_OPAQUE[0], EPOXY_OPAQUE[1]))

    def _uv(self, f, g):
        on = C.ramp(f, 147, 150) * (1 - C.ramp(f, 155, 158))
        J = Vector((g / 2.0, 0.0, 0.08))
        # REVIEW4 item 4: no slide any more (the tip faces crossed the world-fixed fade planes as floating discs and
        # cups). The heads appear IN PLACE with a short HOLDOUT time fade (UV_IN, deterministic alpha on sleeve, ferrule
        # and tip), stay in place after UV off, and leave with the rest of the set in the micro -> module dissolve
        # (158-162). The world-fixed axis fade along each sleeve (UV_FADE) is kept.
        alpha = C.ramp(f, *UV_IN)
        for k, e in enumerate(self.uv_tips):
            d, dist = self.uv_dirs[k]
            e.location = J + d * dist
            self.uv_cones[k].scale = (dist - 0.12, 1.0, 1.0)
            e.hide_render = alpha <= 0.002
            for ch in e.children:
                ch.hide_render = alpha <= 0.002
            C.set_ctrl(self.m_sleeve[k], 'CTRL_alpha', alpha)
            C.set_ctrl(self.m_ferrule[k], 'CTRL_alpha', alpha)
        C.set_ctrl(self.m_uvdisc, 'CTRL_level', on * alpha + 0.0)
        C.set_ctrl(self.m_uvcone, 'CTRL_level', 0.40 * on * alpha)
        C.set_ctrl(self.m_uvcone, 'CTRL_len', 1.0)
        C.set_ctrl(self.m_epoxy, 'CTRL_uv', on)
        self.uv_light.data.energy = 700.0 * on


def bead_bm(g, fill, yd=-1.45):
    """Low meniscus fillet bridging the chip top edge and the FAU end face, wicking along Y (front -> back).
    Section (XZ): fills the gap down to z = -0.20, rises in a smooth concave fillet from the chip top
    (x = -0.20) to the FAU face at z = +0.13 (<= 0.15 above the chip top). 28 arc steps; the ends taper
    (height and width shrink toward the meniscus tips)."""
    y0, y1 = yd - (yd + 1.45) * fill, yd + (1.45 - yd) * fill     # wicks both ways from the dispense point
    n_arc = 28
    zt = -0.008                       # chip top
    rx, rz = g + 0.20, 0.138
    cx, cz = g - rx, zt + rz          # concave fillet: centre above the chip top, in front of the FAU face
    sec = [(0.0, -0.20), (g + 0.012, -0.20)]
    for i in range(n_arc + 1):
        a = math.radians(90.0 * i / n_arc)
        x = cx + rx * math.cos(a) + (0.012 if i == 0 else 0.0)
        z = cz - rz * math.sin(a)
        sec.append((x + 0.012 * math.cos(a) if i else x, max(z, zt + 0.0015) if i == n_arc else z))
    sec.append((-0.002, zt + 0.0015))
    sec.append((-0.002, -0.20))
    ny = 40
    bm = bmesh.new()
    rings = []
    for j in range(ny + 1):
        y = y0 + (y1 - y0) * j / ny
        dend = min(y - y0, y1 - y)
        k = math.sqrt(C.clamp01(dend / 0.28)) if (y1 - y0) > 1e-6 else 0.0
        k = max(k, 0.06)
        ring = []
        for x, z in sec:
            # shrink toward the gap bottom-centre so the ends taper down into the gap
            xx = g / 2 + (x - g / 2) * k
            zz = -0.20 + (z + 0.20) * k
            ring.append(bm.verts.new((xx, y, zz)))
        rings.append(ring)
    n = len(sec)
    for j in range(ny):
        for i in range(n):
            i2 = (i + 1) % n
            f = bm.faces.new((rings[j][i], rings[j][i2], rings[j + 1][i2], rings[j + 1][i]))
            f.smooth = True
    bm.faces.new(list(reversed(rings[0])))
    bm.faces.new(rings[-1])
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm


def build(coll, **kw):
    return MicroShot(coll)
