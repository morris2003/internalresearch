"""The CORONA inline line (illustration): exterior shell + cut-away interior, built procedurally.

Layout along +X (the production direction), floor at z = 0, front face toward -Y:
    load module (glass frame, robot, conveyor)  x -6.3 .. -4.5
    six chambers, pitch 1.5, valves with slits   x -4.5 ..  4.5
        load/bake, plasma clean, SUS sputter, Cu sputter, SUS sputter, unload
    end module (lift)                            x  4.5 ..  5.4
White cabinet below the chambers holds the turbo pumps and the tray return conveyor.

Collections:
    LINE_COMMON    always visible in the line views (back walls, floors, ceilings, tops, frame)
    LINE_SHELL     exterior only: front doors, chamber front walls, front/side glass, HMI
    LINE_INTERIOR  trays, rollers, cathodes, glows, pumps (seen through the cut)
    LINE_LIGHTS    studio rig + process lights
    LINE_FLOOR     shadow catcher

Chamber count/order follow Lincotech's patents (pr-60), not the real CORONA; tray size,
package count and pitch are artistic.
"""
import math
import random

import bpy
from mathutils import Vector

from common import (ACCENT_CYAN, ACCENT_VIOLET, WARM, area_light, box, box_minmax, bump, clamp, collection,
                    ctrl, cyl, flange, lerp, mat_emit, mat_glass, mat_pbr, mnode, principled, ramp,
                    set_ctrl, smooth, torus, _nodes)

PITCH = 1.5
XS = [-3.75, -2.25, -0.75, 0.75, 2.25, 3.75]
ST_NAMES = ['load', 'clean', 'sus1', 'cu', 'sus2', 'unload']
X0, X1 = -4.5, 4.5              # chamber run
LM = (-6.3, -4.5)               # load module
EM = (4.5, 5.4)                 # end module
CAB_Y = 0.6                     # cabinet half depth
CH_Y = 0.42                     # chamber inner half depth
Z_DECK = 0.96                   # top of the cabinet / bottom of the chambers
Z_IN0, Z_IN1 = 1.0, 1.56        # chamber interior
Z_TOP = 1.62                    # chamber ceiling top
ROLL_Z, ROLL_R = 1.075, 0.022
TRAY_Z = ROLL_Z + ROLL_R        # underside of a tray
TRAY_W, TRAY_D = 0.95, 0.62
PKG = (0.10, 0.077, 0.0277, 0.0077)   # x, y, mould h, substrate h  (hero package / 13)
PKG_GRID = (6, 5)
PKG_PITCH = (0.14, 0.108)
TAPE_TOP = TRAY_Z + 0.0075
TGT_Z = 1.475                   # target face (underside)
TGT = (0.86, 0.46)


# ------------------------------------------------------------------ materials
def materials():
    M = {}
    M['white'] = mat_pbr('Powder white', (0.62, 0.64, 0.655), rough=0.42, spec=0.45, bump=0.03,
                         noise_scale=380.0, bump_dist=0.0015)
    M['white_dk'] = mat_pbr('Powder white shade', (0.48, 0.50, 0.52), rough=0.5)
    M['steel'] = mat_pbr('Brushed stainless', (0.60, 0.62, 0.64), metal=1.0, rough=0.28, rough_var=0.05,
                         stretch=(1.0, 70.0, 70.0), noise_scale=5.0, bump=0.01)
    M['steel_v'] = mat_pbr('Brushed stainless vertical', (0.60, 0.62, 0.64), metal=1.0, rough=0.3,
                           rough_var=0.05, stretch=(70.0, 70.0, 1.0), noise_scale=5.0)
    M['inner'] = mat_pbr('Chamber interior', (0.075, 0.08, 0.09), metal=0.7, rough=0.4, rough_var=0.06,
                         noise_scale=9.0)
    M['cut'] = mat_pbr('Section face', (0.34, 0.36, 0.39), rough=0.6)
    M['valve'] = mat_pbr('Valve body', (0.36, 0.37, 0.39), metal=1.0, rough=0.34, rough_var=0.04,
                         stretch=(70.0, 70.0, 1.0), noise_scale=5.0)
    M['alu'] = mat_pbr('Anodised aluminium', (0.70, 0.72, 0.74), metal=1.0, rough=0.36)
    M['dark'] = mat_pbr('Dark polymer', (0.025, 0.027, 0.03), rough=0.45)
    M['rubber'] = mat_pbr('Rubber', (0.03, 0.03, 0.032), rough=0.7)
    M['roller'] = mat_pbr('Roller', (0.07, 0.075, 0.08), metal=0.4, rough=0.42)
    M['glass'] = mat_glass('Clear panel')
    M['viewport'] = mat_pbr('Viewport glass', (0.01, 0.012, 0.016), rough=0.05, coat=1.0, coat_rough=0.02)
    M['copper'] = mat_pbr('Copper target', (0.93, 0.56, 0.40), metal=1.0, rough=0.3, rough_var=0.06,
                          noise_scale=40.0)
    M['sus'] = mat_pbr('SUS target', (0.55, 0.56, 0.58), metal=1.0, rough=0.34, rough_var=0.06,
                       noise_scale=40.0)
    M['backing'] = mat_pbr('Backing plate', (0.62, 0.40, 0.27), metal=1.0, rough=0.4)
    M['mag_n'] = mat_pbr('Magnet N', (0.40, 0.07, 0.08), metal=0.3, rough=0.4)
    M['mag_s'] = mat_pbr('Magnet S', (0.07, 0.14, 0.42), metal=0.3, rough=0.4)
    M['yoke'] = mat_pbr('Yoke', (0.10, 0.10, 0.11), metal=1.0, rough=0.45)
    M['reflector'] = mat_pbr('Heater reflector', (0.95, 0.80, 0.55), metal=1.0, rough=0.25)
    M['tape'] = mat_pbr('Tray tape', (0.50, 0.58, 0.64), rough=0.35, coat=0.5)
    M['tray'] = mat_pbr('Tray frame', (0.66, 0.68, 0.70), metal=1.0, rough=0.3)
    M['pump'] = mat_pbr('Pump body', (0.70, 0.72, 0.74), metal=1.0, rough=0.25)
    M['pump_cap'] = mat_pbr('Pump cap', (0.035, 0.07, 0.20), rough=0.35, coat=0.4)
    M['screen'] = screen_mat()
    M['lamp_g'] = mat_pbr('Stack green lit', (0.08, 0.6, 0.2), rough=0.15, coat=1.0,
                          emission=(0.25, 1.0, 0.42), strength=5.0)
    M['lamp_a'] = mat_pbr('Stack amber', (0.55, 0.28, 0.02), rough=0.15, coat=1.0)
    M['lamp_r'] = mat_pbr('Stack red', (0.40, 0.015, 0.02), rough=0.15, coat=1.0)
    M['beacon'] = mat_pbr('Beacon', (0.8, 0.35, 0.03), rough=0.2, coat=1.0)
    M['heater'] = mat_emit('Heater lamp', (1.0, 0.42, 0.12), 14.0)
    M['plasma'] = mat_emit('Plasma ring', (0.55, 0.32, 1.0), 7.0, fade_edges=0.4, alpha=0.85)
    M['plasma_core'] = mat_emit('Plasma core', (0.68, 0.50, 1.0), 8.0, fade_edges=0.35, alpha=0.9)
    M['plasma_haze'] = mat_emit('Plasma haze', (0.48, 0.28, 1.0), 1.4, fade_edges=0.45, alpha=0.3)
    M['clean_glow'] = sheet_mat('Clean plasma', (0.32, 0.55, 1.0), 2.6, 0.5, 0.075, 0.30)
    M['pkg_mold'] = pkg_mat('Package mould (line)', (0.014, 0.015, 0.017), 0.62)
    M['pkg_sub'] = pkg_mat('Package substrate (line)', (0.02, 0.16, 0.06), 0.35)
    return M


def screen_mat():
    m = bpy.data.materials.new('HMI screen')
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = principled(N, (0.004, 0.006, 0.01), rough=0.05, coat=1.0, coat_rough=0.02)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])
    cr = N.new('ShaderNodeValToRGB')
    cr.color_ramp.elements[0].color = (0.02, 0.10, 0.22, 1)
    cr.color_ramp.elements[1].color = (0.10, 0.42, 0.50, 1)
    L.new(sep.outputs['Z'], cr.inputs['Fac'])
    L.new(cr.outputs['Color'], p.inputs['Emission Color'])
    p.inputs['Emission Strength'].default_value = 1.4
    L.new(p.outputs['BSDF'], out.inputs['Surface'])
    return m


def pkg_mat(name, base, rough):
    """Line-scale package: mould (or substrate) that turns into the deposited film.

    Reads object custom properties (Attribute node, type OBJECT): clean, sus, cu, cap (0..1)."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')

    def attr(nm):
        a = N.new('ShaderNodeAttribute')
        a.attribute_type = 'OBJECT'
        a.attribute_name = nm
        return a.outputs['Fac']
    b0 = principled(N, base, rough=rough, spec=0.35)
    b1 = principled(N, tuple(c * 1.6 + 0.004 for c in base), rough=rough * 0.7, spec=0.45)
    sus = principled(N, (0.34, 0.35, 0.37), metal=1.0, rough=0.36)
    cu = principled(N, (0.93, 0.58, 0.42), metal=1.0, rough=0.28)
    cap = principled(N, (0.64, 0.65, 0.67), metal=1.0, rough=0.26)
    sh = b0.outputs[0]
    for fac, bs in ((attr('clean'), b1), (attr('sus'), sus), (attr('cu'), cu), (attr('cap'), cap)):
        mix = N.new('ShaderNodeMixShader')
        L.new(fac, mix.inputs['Fac'])
        L.new(sh, mix.inputs[1])
        L.new(bs.outputs[0], mix.inputs[2])
        sh = mix.outputs[0]
    L.new(sh, out.inputs['Surface'])
    return m


# ------------------------------------------------------------------ geometry helpers
def racetrack(name, length, width, z, radius, mat, coll, x=0.0, y=0.0):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    sp = cu.splines.new('POLY')
    a, rr = length / 2 - width / 2, width / 2
    pts = []
    for i in range(25):
        t = -math.pi / 2 + math.pi * i / 24
        pts.append((a + rr * math.cos(t), rr * math.sin(t)))
    for i in range(25):
        t = math.pi / 2 + math.pi * i / 24
        pts.append((-a + rr * math.cos(t), rr * math.sin(t)))
    sp.points.add(len(pts) - 1)
    for p, (px, py) in zip(sp.points, pts):
        p.co = (px, py, 0, 1)
    sp.use_cyclic_u = True
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.location = (x, y, z)
    cu.materials.append(mat)
    return ob


def ellipsoid(name, radii, loc, mat, coll):
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=40, v_segments=20, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * radii[0], v.co.y * radii[1], v.co.z * radii[2]))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    ob.location = loc
    me.materials.append(mat)
    return ob


def sheet_mat(name, color, strength, hx, decay, alpha):
    """Emission for a stack of vertical glow sheets: dense just above the carrier, fading upward
    (exponential, length `decay`) and toward the sheet ends (|x| > hx). CTRL_level scales it."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = ctrl(nt, 'CTRL_level', 1.0)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    hz = mnode(N, L, 'EXPONENT', mnode(N, L, 'DIVIDE', mnode(N, L, 'MULTIPLY', sep.outputs['Z'], -1.0), decay))
    ax = mnode(N, L, 'DIVIDE', mnode(N, L, 'ABSOLUTE', sep.outputs['X']), hx)
    mr = N.new('ShaderNodeMapRange')
    mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = 0.72
    mr.inputs['From Max'].default_value = 1.0
    mr.inputs['To Min'].default_value = 1.0
    mr.inputs['To Max'].default_value = 0.0
    L.new(ax, mr.inputs['Value'])
    bot = N.new('ShaderNodeMapRange')
    bot.interpolation_type = 'SMOOTHSTEP'
    bot.inputs['From Min'].default_value = 0.0
    bot.inputs['From Max'].default_value = 0.012
    L.new(sep.outputs['Z'], bot.inputs['Value'])
    w = mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', hz, mr.outputs['Result']), bot.outputs['Result'])
    w = mnode(N, L, 'MULTIPLY', w, lvl)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(mnode(N, L, 'MULTIPLY', w, strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mnode(N, L, 'MULTIPLY', w, alpha, clamp_=True), mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def glow_sheets(name, xc, z0, mat, coll, n=6, length=1.0, height=0.2, depth=0.5):
    """n vertical planes (x-z) across the tray depth: reads as a soft glowing layer from the front."""
    import bmesh
    obs = []
    for k in range(n):
        y = -depth / 2 + depth * k / (n - 1)
        bm = bmesh.new()
        v = [bm.verts.new(p) for p in ((-length / 2, 0, 0), (length / 2, 0, 0), (length / 2, 0, height), (-length / 2, 0, height))]
        bm.faces.new(v)
        me = bpy.data.meshes.new('%s%d' % (name, k))
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(me.name, me)
        coll.objects.link(ob)
        ob.location = (xc, y, z0)
        me.materials.append(mat)
        ob.visible_shadow = False
        obs.append(ob)
    return obs


def rounded_slab(name, size, loc, mat, coll):
    """Soft pillow-shaped glow volume (box with a strong bevel)."""
    ob = box(name, size, loc, mat, coll, bevel=min(size) * 0.48, segs=4)
    return ob


# ------------------------------------------------------------------ build
class Line:
    pass


def build(scene):
    L = Line()
    L.M = M = materials()
    C = L.coll = {k: collection(k) for k in ('LINE_COMMON', 'LINE_SHELL', 'LINE_INTERIOR', 'LINE_LIGHTS',
                                             'LINE_FLOOR')}
    com, shell, inn = C['LINE_COMMON'], C['LINE_SHELL'], C['LINE_INTERIOR']
    _cabinet(M, com, shell, inn)
    _chambers(L, M, com, shell, inn)
    _top_services(M, com)
    _load_module(L, M, com, shell, inn)
    _end_module(L, M, com, shell, inn)
    _trays(L, M, inn)
    _return_conveyor(L, M, inn)
    _lights(L, C['LINE_LIGHTS'])
    _floor(C['LINE_FLOOR'])
    return L


def _cabinet(M, com, shell, inn):
    W = M['white']
    # frame: deck, base, back, end panels, posts
    box_minmax('cab_deck', (X0, -CAB_Y, Z_DECK - 0.05), (X1, CAB_Y, Z_DECK), W, com, bevel=0.006)
    box_minmax('cab_base', (X0, -CAB_Y, 0.06), (X1, CAB_Y, 0.10), W, com, bevel=0.006)
    box_minmax('cab_back', (X0, CAB_Y - 0.03, 0.10), (X1, CAB_Y, Z_DECK - 0.05), W, com)
    for k, x in enumerate([X0 + 0.025] + [b for b in (-3.0, -1.5, 0.0, 1.5, 3.0)] + [X1 - 0.025]):
        box_minmax('cab_post%d' % k, (x - 0.025, -CAB_Y, 0.10), (x + 0.025, -CAB_Y + 0.05, Z_DECK - 0.05), W, com,
                   bevel=0.004)
        for y in (-CAB_Y + 0.06, CAB_Y - 0.06):
            cyl('foot%d_%.1f' % (k, y), 0.028, 0.06, (x, y, 0.03), 'Z', M['rubber'], com, verts=16)
    # front doors (exterior only), one pair per chamber
    for i, xc in enumerate(XS):
        for j, (a, b) in enumerate(((xc - 0.7, xc - 0.01), (xc + 0.01, xc + 0.7))):
            box_minmax('door%d%d' % (i, j), (a + 0.005, -CAB_Y - 0.012, 0.13), (b - 0.005, -CAB_Y + 0.004, Z_DECK - 0.07),
                       W, shell, bevel=0.006)
            hx = b - 0.06 if j == 0 else a + 0.06
            box_minmax('handle%d%d' % (i, j), (hx - 0.008, -CAB_Y - 0.03, 0.46), (hx + 0.008, -CAB_Y - 0.012, 0.62),
                       M['dark'], shell, bevel=0.003)
    box_minmax('kick', (X0, -CAB_Y - 0.004, 0.06), (X1, -CAB_Y + 0.02, 0.13), M['white_dk'], shell)
    # cut faces of the deck and base, visible once the doors are gone
    box_minmax('cab_deck_cut', (X0, -CAB_Y - 0.002, Z_DECK - 0.05), (X1, -CAB_Y + 0.001, Z_DECK), M['cut'], inn)


def _valve(name, x, M, com):
    """Gate-valve housing between chambers with the tray slit (z 1.05..1.2, |y| < 0.38)."""
    s0, s1, ys = 1.05, 1.20, 0.38
    hw = 0.06
    S = M['valve']
    obs = [box_minmax(name + '_lo', (x - hw, -0.5, Z_DECK), (x + hw, 0.5, s0), S, com),
           box_minmax(name + '_hi', (x - hw, -0.5, s1), (x + hw, 0.5, Z_TOP + 0.02), S, com),
           box_minmax(name + '_sf', (x - hw, -0.5, s0), (x + hw, -ys, s1), S, com),
           box_minmax(name + '_sb', (x - hw, ys, s0), (x + hw, 0.5, s1), S, com),
           box_minmax(name + '_cut', (x - hw, -0.502, Z_DECK), (x + hw, -0.499, Z_TOP + 0.02), M['cut'], com)]
    # valve actuator on top
    cyl(name + '_act', 0.045, 0.16, (x, 0.1, Z_TOP + 0.1), 'Z', M['steel'], com, verts=24)
    return obs


def _chambers(L, M, com, shell, inn):
    I = M['inner']
    L.plasma, L.heater_mats, L.lights_proc = {}, [], {}
    for k, x in enumerate([-4.5, -3.0, -1.5, 0.0, 1.5, 3.0, 4.5]):
        _valve('valve%d' % k, x, M, com)
    for i, (xc, nm) in enumerate(zip(XS, ST_NAMES)):
        a, b = xc - 0.69, xc + 0.69
        box_minmax(nm + '_floor', (a, -0.5, Z_DECK), (b, 0.5, Z_IN0), I, com)
        box_minmax(nm + '_ceil', (a, -0.5, Z_IN1), (b, 0.5, Z_TOP), I, com)
        box_minmax(nm + '_back', (a, CH_Y, Z_IN0), (b, 0.5, Z_IN1), I, com)
        box_minmax(nm + '_ceil_out', (a, -0.5, Z_TOP - 0.003), (b, 0.5, Z_TOP + 0.004), M['steel'], com)
        box_minmax(nm + '_back_out', (a, 0.5 - 0.004, Z_DECK), (b, 0.503, Z_TOP), M['steel_v'], com)
        for (z0, z1) in ((Z_DECK, Z_IN0), (Z_IN1, Z_TOP)):
            box_minmax(nm + '_cut%.2f' % z0, (a, -0.502, z0), (b, -0.499, z1), M['cut'], com)
        # front wall with viewport (exterior)
        box_minmax(nm + '_front', (a, -0.5, Z_DECK), (b, -0.42, Z_TOP), M['steel_v'], shell)
        cyl(nm + '_vp_ring', 0.105, 0.03, (xc - 0.25, -0.51, 1.29), 'Y', M['steel'], shell, verts=40)
        cyl(nm + '_vp', 0.08, 0.034, (xc - 0.25, -0.511, 1.29), 'Y', M['viewport'], shell, verts=40)
        for kk, dx in enumerate((0.2, 0.42)):
            cyl(nm + '_kf%d' % kk, 0.035, 0.05, (xc + dx, -0.52, 1.36 - 0.12 * kk), 'Y', M['steel'], shell, verts=20)
        cyl(nm + '_gauge', 0.03, 0.07, (xc + 0.55, -0.53, 1.45), 'Y', M['dark'], shell, verts=20)
        # rollers
        for r in range(9):
            rx = xc - 0.6 + r * 0.15
            cyl('%s_roll%d' % (nm, r), ROLL_R, 0.78, (rx, 0.0, ROLL_Z), 'Y', M['roller'], inn, verts=20)
        # turbo pump hanging under the chamber
        px, py = xc + 0.32, 0.28
        cyl(nm + '_neck', 0.075, 0.12, (px, py, Z_DECK - 0.06 - 0.06), 'Z', M['pump'], inn, verts=32)
        cyl(nm + '_pflange', 0.105, 0.025, (px, py, Z_DECK - 0.19), 'Z', M['pump'], inn, verts=40)
        cyl(nm + '_pump', 0.095, 0.26, (px, py, Z_DECK - 0.33), 'Z', M['pump'], inn, verts=40)
        cyl(nm + '_pcap', 0.09, 0.06, (px, py, Z_DECK - 0.49), 'Z', M['pump_cap'], inn, verts=40)
        cyl(nm + '_fore', 0.022, 0.42, (px, py, Z_DECK - 0.72), 'Z', M['steel'], inn, verts=16)
        # station-specific process hardware
        if nm == 'load':
            box_minmax('load_refl', (xc - 0.62, -0.38, Z_IN1 - 0.012), (xc + 0.62, 0.38, Z_IN1), M['reflector'], inn)
            for kk in range(5):
                lx = xc - 0.48 + kk * 0.24
                ob = cyl('heater%d' % kk, 0.014, 0.7, (lx, 0.0, Z_IN1 - 0.045), 'Y', M['heater'], inn, verts=16)
            L.lights_proc['load'] = area_light('heat_light', (xc, 0, Z_IN1 - 0.08), (xc, 0, 1.0), 1.1, 0.6, 0.0,
                                               (1.0, 0.55, 0.25), L.coll['LINE_LIGHTS'], spread=150)
        elif nm == 'clean':
            box_minmax('clean_elec', (xc - 0.56, -0.33, Z_IN1 - 0.035), (xc + 0.56, 0.33, Z_IN1 - 0.008), M['steel'], inn,
                       bevel=0.004)
            box_minmax('clean_ins', (xc - 0.6, -0.36, Z_IN1 - 0.008), (xc + 0.6, 0.36, Z_IN1), M['dark'], inn)
            L.clean_sheets = glow_sheets('clean_glow', xc, TAPE_TOP + 0.03, M['clean_glow'], inn)
            L.lights_proc['clean'] = area_light('clean_light', (xc, 0, TAPE_TOP + 0.14), (xc, 0, 1.0), 0.95, 0.6, 0.0,
                                                (0.45, 0.65, 1.0), L.coll['LINE_LIGHTS'], spread=160)
        elif nm in ('sus1', 'cu', 'sus2'):
            tm = M['copper'] if nm == 'cu' else M['sus']
            tz = TGT_Z
            box_minmax(nm + '_housing_top', (xc - 0.5, -0.29, tz + 0.06), (xc + 0.5, 0.29, Z_IN1), M['steel'], inn)
            box_minmax(nm + '_housing_back', (xc - 0.5, 0.25, tz + 0.037), (xc + 0.5, 0.29, tz + 0.06), M['steel'], inn)
            for sx in (-1, 1):
                box_minmax(nm + '_housing_end%d' % sx, (xc + sx * 0.5 - 0.02, -0.29, tz + 0.037),
                           (xc + sx * 0.5 + 0.02, 0.29, tz + 0.06), M['steel'], inn)
            box_minmax(nm + '_yoke', (xc - 0.46, -0.25, tz + 0.054), (xc + 0.46, 0.25, tz + 0.06), M['yoke'], inn)
            # magnets: centre bar (N) and the opposite outer ring (S), seen through the open front
            box_minmax(nm + '_magc', (xc - 0.3, -0.03, tz + 0.037), (xc + 0.3, 0.03, tz + 0.054), M['mag_n'], inn,
                       bevel=0.002)
            for yy in (-0.2, 0.2):
                box_minmax(nm + '_mago%.1f' % yy, (xc - 0.43, yy - 0.03, tz + 0.037), (xc + 0.43, yy + 0.03, tz + 0.054),
                           M['mag_s'], inn, bevel=0.002)
            for sx in (-1, 1):
                box_minmax(nm + '_mage%d' % sx, (xc + sx * 0.4 - 0.03, -0.17, tz + 0.037), (xc + sx * 0.4 + 0.03, 0.17, tz + 0.054),
                           M['mag_s'], inn, bevel=0.002)
            box_minmax(nm + '_backing', (xc - 0.46, -0.25, tz + 0.025), (xc + 0.46, 0.25, tz + 0.037), M['backing'], inn)
            box_minmax(nm + '_target', (xc - TGT[0] / 2, -TGT[1] / 2, tz), (xc + TGT[0] / 2, TGT[1] / 2, tz + 0.025), tm, inn,
                       bevel=0.003)
            # dark-space shield (anode frame) around the target
            for (lo, hi) in (((xc - 0.5, -0.3, tz - 0.012), (xc + 0.5, -0.255, tz - 0.004)),
                             ((xc - 0.5, 0.255, tz - 0.012), (xc + 0.5, 0.3, tz - 0.004)),
                             ((xc - 0.5, -0.255, tz - 0.012), (xc - 0.455, 0.255, tz - 0.004)),
                             ((xc + 0.455, -0.255, tz - 0.012), (xc + 0.5, 0.255, tz - 0.004))):
                box_minmax(nm + '_anode', lo, hi, M['steel'], inn)
            ring = racetrack(nm + '_ring', 0.68, 0.26, tz - 0.016, 0.012, M['plasma_core'], inn, x=xc)
            glow = racetrack(nm + '_glow', 0.68, 0.26, tz - 0.02, 0.034, M['plasma'], inn, x=xc)
            haze = ellipsoid(nm + '_haze', (0.46, 0.22, 0.07), (xc, 0, tz - 0.05), M['plasma_haze'], inn)
            L.plasma[nm] = (ring, glow, haze)
            L.lights_proc[nm] = area_light(nm + '_plight', (xc, 0, tz - 0.035), (xc, 0, 1.0), 0.7, 0.3, 0.0,
                                           (0.62, 0.45, 1.0), L.coll['LINE_LIGHTS'], spread=170)


def _top_services(M, com):
    S = M['steel']
    for xc, nm in zip(XS, ST_NAMES):
        if nm in ('sus1', 'cu', 'sus2'):
            box_minmax(nm + '_lid', (xc - 0.52, -0.33, Z_TOP), (xc + 0.52, 0.33, Z_TOP + 0.11), S, com, bevel=0.01)
            cyl(nm + '_conn', 0.06, 0.08, (xc - 0.25, -0.05, Z_TOP + 0.15), 'Z', M['dark'], com, verts=24)
            cyl(nm + '_conn2', 0.04, 0.05, (xc + 0.25, -0.05, Z_TOP + 0.135), 'Z', S, com, verts=24)
            for yy in (0.12, 0.2):
                cyl(nm + '_wl%.2f' % yy, 0.014, 0.3, (xc + 0.1, yy + 0.15, Z_TOP + 0.13), 'Y', S, com, verts=12)
        elif nm == 'clean':
            box_minmax('clean_match', (xc - 0.22, -0.2, Z_TOP), (xc + 0.22, 0.2, Z_TOP + 0.2), M['white'], com, bevel=0.01)
            cyl('clean_rf', 0.03, 0.25, (xc, 0.3, Z_TOP + 0.12), 'Y', M['dark'], com, verts=12)
        else:
            cyl(nm + '_topflange', 0.16, 0.04, (xc, 0.0, Z_TOP + 0.02), 'Z', S, com, verts=48)
            cyl(nm + '_topcap', 0.11, 0.05, (xc, 0.0, Z_TOP + 0.06), 'Z', S, com, verts=48)
    # services along the back of the chamber run
    for k, (yy, zz, r) in enumerate(((0.42, Z_TOP + 0.06, 0.022), (0.36, Z_TOP + 0.05, 0.016), (0.47, Z_TOP + 0.16, 0.02))):
        cyl('svc_pipe%d' % k, r, X1 - X0, ((X0 + X1) / 2, yy, zz), 'X', S, com, verts=16)
    box_minmax('cable_tray', (X0, 0.5, Z_TOP + 0.21), (X1, 0.6, Z_TOP + 0.24), M['alu'], com)


def _load_module(L, M, com, shell, inn):
    a, b = LM
    W = M['white']
    box_minmax('lm_base', (a, -0.65, 0.06), (b, 0.65, Z_DECK), W, com, bevel=0.008)
    for j, (u, v) in enumerate(((a + 0.02, (a + b) / 2 - 0.01), ((a + b) / 2 + 0.01, b - 0.02))):
        box_minmax('lm_door%d' % j, (u, -0.662, 0.14), (v, -0.648, Z_DECK - 0.06), W, shell, bevel=0.005)
        box_minmax('lm_handle%d' % j, (v - 0.07, -0.68, 0.5), (v - 0.054, -0.662, 0.64), M['dark'], shell)
    for y in (-0.6, 0.6):
        for x in (a + 0.05, b - 0.05):
            cyl('lm_foot%.1f%.1f' % (x, y), 0.03, 0.06, (x, y, 0.03), 'Z', M['rubber'], com, verts=16)
    # aluminium frame of the glass enclosure
    zt = 2.32
    A = M['alu']
    for x in (a + 0.02, b - 0.02):
        for y in (-0.63, 0.63):
            box_minmax('lm_post', (x - 0.02, y - 0.02, Z_DECK), (x + 0.02, y + 0.02, zt), A, com, bevel=0.004)
    for z in (Z_DECK + 0.02, 1.68, zt - 0.02):
        for y in (-0.63, 0.63):
            box_minmax('lm_rail', (a, y - 0.02, z - 0.02), (b, y + 0.02, z + 0.02), A, com, bevel=0.004)
        box_minmax('lm_rail_side', (a, -0.63, z - 0.02), (a + 0.04, 0.63, z + 0.02), A, com, bevel=0.004)
    box_minmax('lm_mid_post', ((a + b) / 2 - 0.018, -0.648, Z_DECK), ((a + b) / 2 + 0.018, -0.612, zt), A, shell, bevel=0.003)
    # glass: front and left side are part of the shell, the back stays
    for ((lo, hi), coll) in ((((a + 0.04, -0.637, Z_DECK + 0.04), (b - 0.04, -0.627, zt - 0.04)), shell),
                             (((a + 0.002, -0.61, Z_DECK + 0.04), (a + 0.012, 0.61, zt - 0.04)), shell),
                             ):
        box_minmax('lm_glass', lo, hi, M['glass'], coll)
    # opaque back wall: nothing behind the glass shows the floor (shadow catcher) through it
    M['panel'] = mat_pbr('Back panel grey', (0.22, 0.23, 0.25), rough=0.5)
    box_minmax('lm_backwall', (a + 0.02, 0.6, Z_DECK), (b - 0.02, 0.625, zt), M['panel'], com)
    box_minmax('lm_rightwall', (b - 0.03, -0.62, Z_TOP + 0.02), (b - 0.005, 0.62, zt), M['white_dk'], com)
    # filter-fan unit on top + stack light + beacon
    box_minmax('lm_ffu', (a, -0.65, zt), (b, 0.65, zt + 0.26), W, com, bevel=0.012)
    box_minmax('lm_ffu_grille', (a + 0.1, -0.55, zt + 0.26), (b - 0.1, 0.55, zt + 0.268), M['white_dk'], com)
    sx, sy = a + 0.12, -0.5
    cyl('st_pole', 0.012, 0.12, (sx, sy, zt + 0.32), 'Z', A, com, verts=12)
    for k, mt in enumerate((M['lamp_g'], M['lamp_a'], M['lamp_r'])):
        cyl('st_lamp%d' % k, 0.032, 0.05, (sx, sy, zt + 0.405 + 0.052 * k), 'Z', mt, com, verts=24)
    cyl('st_cap', 0.032, 0.014, (sx, sy, zt + 0.565), 'Z', M['dark'], com, verts=24)
    cyl('beacon', 0.03, 0.05, (a + 0.26, -0.5, zt + 0.285), 'Z', M['beacon'], com, verts=24)
    # HMI screen on the front (exterior only)
    box_minmax('hmi_back', (a + 0.12, -0.69, 0.6), (a + 0.44, -0.655, 0.84), M['white_dk'], shell, bevel=0.008)
    box_minmax('hmi', (a + 0.135, -0.694, 0.615), (a + 0.425, -0.689, 0.825), M['screen'], shell)
    # conveyor rollers inside
    for r in range(10):
        rx = a + 0.12 + r * 0.17
        cyl('lm_roll%d' % r, ROLL_R, 0.78, (rx, 0.0, ROLL_Z), 'Y', M['roller'], inn, verts=20)
    for yy in (-0.41, 0.41):
        box_minmax('lm_conv_rail', (a + 0.05, yy - 0.012, Z_DECK), (b, yy + 0.012, ROLL_Z + 0.01), A, inn)
    # entrance door of the load chamber (stage 2): slides down over the slit
    L.door = box_minmax('entrance_door', (X0 - 0.085, -0.4, 1.04), (X0 - 0.062, 0.4, 1.215), M['steel'], inn, bevel=0.004)
    for yy in (-0.43, 0.43):
        box_minmax('door_guide', (X0 - 0.09, yy - 0.025, 1.0), (X0 - 0.06, yy + 0.025, 1.5), M['steel'], inn)
    # SCARA robot at the back
    L.robot = _robot(M, inn, (a + 0.36, 0.4))
    L.lm_light = area_light('lm_light', ((a + b) / 2, 0.0, zt - 0.05), ((a + b) / 2, 0.0, 1.0), 1.6, 1.1, 40.0,
                            (1.0, 0.98, 0.95), L.coll['LINE_LIGHTS'], spread=150)


def _robot(M, coll, xy):
    W = M['white']
    x, y = xy
    cyl('rb_base', 0.11, 0.36, (x, y, Z_DECK + 0.18), 'Z', W, coll, verts=40)
    j1 = bpy.data.objects.new('rb_j1', None)
    coll.objects.link(j1)
    j1.location = (x, y, Z_DECK + 0.4)
    l1 = box_minmax('rb_l1', (-0.06, -0.06, -0.04), (0.42, 0.06, 0.04), W, coll, bevel=0.02)
    l1.parent = j1
    cyl('rb_c1', 0.085, 0.09, (0, 0, 0), 'Z', W, coll, verts=32).parent = j1
    j2 = bpy.data.objects.new('rb_j2', None)
    coll.objects.link(j2)
    j2.parent = j1
    j2.location = (0.42, 0, 0.07)
    l2 = box_minmax('rb_l2', (-0.05, -0.05, -0.03), (0.34, 0.05, 0.03), W, coll, bevel=0.018)
    l2.parent = j2
    cyl('rb_c2', 0.07, 0.07, (0, 0, 0), 'Z', W, coll, verts=32).parent = j2
    q = cyl('rb_quill', 0.016, 0.3, (0.34, 0, -0.1), 'Z', M['alu'], coll, verts=12)
    q.parent = j2
    g = box_minmax('rb_grip', (0.26, -0.06, -0.26), (0.42, 0.06, -0.245), M['dark'], coll)
    g.parent = j2
    return j1, j2


def _end_module(L, M, com, shell, inn):
    a, b = EM
    W = M['white']
    zt = 1.86
    box_minmax('em_back', (a, 0.56, 0.06), (b, 0.6, zt), W, com)
    box_minmax('em_side', (b - 0.04, -0.6, 0.06), (b, 0.6, zt), W, com, bevel=0.006)
    box_minmax('em_top', (a, -0.6, zt - 0.04), (b, 0.6, zt), W, com, bevel=0.006)
    box_minmax('em_base', (a, -0.6, 0.06), (b, 0.6, 0.1), W, com)
    box_minmax('em_top_cut', (a, -0.602, zt - 0.04), (b, -0.599, zt), M['cut'], com)
    for y in (-0.55, 0.55):
        cyl('em_foot%.1f' % y, 0.028, 0.06, (b - 0.06, y, 0.03), 'Z', M['rubber'], com, verts=16)
    for j, (u, v) in enumerate(((a + 0.01, a + 0.44), (a + 0.46, b - 0.01))):
        box_minmax('em_door%d' % j, (u, -0.612, 0.12), (v, -0.598, zt - 0.06), W, shell, bevel=0.005)
    cyl('em_lamp', 0.03, 0.06, (b - 0.15, -0.45, zt + 0.03), 'Z', M['lamp_r'], com, verts=24)
    # lift: two rails and a platform at the conveyor height
    for yy in (-0.4, 0.4):
        box_minmax('em_rail', ((a + b) / 2 - 0.02, yy - 0.02, 0.1), ((a + b) / 2 + 0.02, yy + 0.02, zt - 0.04), M['alu'], inn)
    for r in range(5):
        cyl('em_roll%d' % r, ROLL_R, 0.78, (a + 0.12 + r * 0.17, 0.0, ROLL_Z), 'Y', M['roller'], inn, verts=20)


def _trays(L, M, inn):
    """Six trays (A..F) of singulated packages, mould side up on tape."""
    L.trays = []
    rnd = random.Random(3)
    for k in range(6):
        e = bpy.data.objects.new('tray%d' % k, None)
        inn.objects.link(e)
        e.location = (XS[k], 0.0, TRAY_Z)
        fr = []
        t = 0.012
        for (lo, hi) in (((-TRAY_W / 2, -TRAY_D / 2, 0), (TRAY_W / 2, -TRAY_D / 2 + 0.035, t)),
                         ((-TRAY_W / 2, TRAY_D / 2 - 0.035, 0), (TRAY_W / 2, TRAY_D / 2, t)),
                         ((-TRAY_W / 2, -TRAY_D / 2 + 0.035, 0), (-TRAY_W / 2 + 0.035, TRAY_D / 2 - 0.035, t)),
                         ((TRAY_W / 2 - 0.035, -TRAY_D / 2 + 0.035, 0), (TRAY_W / 2, TRAY_D / 2 - 0.035, t))):
            o = box_minmax('tray%d_frame' % k, lo, hi, M['tray'], inn, bevel=0.002)
            o.parent = e
        tp = box_minmax('tray%d_tape' % k, (-TRAY_W / 2 + 0.035, -TRAY_D / 2 + 0.035, 0.0055),
                        (TRAY_W / 2 - 0.035, TRAY_D / 2 - 0.035, 0.0075), M['tape'], inn)
        tp.parent = e
        pk = []
        nx, ny = PKG_GRID
        for i in range(nx):
            for j in range(ny):
                px = (i - (nx - 1) / 2) * PKG_PITCH[0]
                py = (j - (ny - 1) / 2) * PKG_PITCH[1]
                z0 = 0.0075
                sub = box_minmax('p%d_%d%d' % (k, i, j), (px - PKG[0] / 2, py - PKG[1] / 2, z0),
                                 (px + PKG[0] / 2, py + PKG[1] / 2, z0 + PKG[3]), M['pkg_sub'], inn)
                mo = box_minmax('pm%d_%d%d' % (k, i, j), (px - PKG[0] / 2, py - PKG[1] / 2, z0 + PKG[3]),
                                (px + PKG[0] / 2, py + PKG[1] / 2, z0 + PKG[3] + PKG[2]), M['pkg_mold'], inn,
                                bevel=0.0018, segs=1)
                for o in (sub, mo):
                    o.parent = e
                    for key in ('clean', 'sus', 'cu', 'cap'):
                        o[key] = 0.0
                pk.append((i, j, px, py, sub, mo))
        L.trays.append((e, pk))


def _return_conveyor(L, M, inn):
    z = 0.34
    for r in range(int((X1 - X0) / 0.25)):
        cyl('ret_roll%d' % r, 0.016, 0.64, (X0 + 0.15 + r * 0.25, -0.18, z), 'Y', M['roller'], inn, verts=16)
    for yy in (-0.52, 0.16):
        box_minmax('ret_rail', (X0, yy - 0.015, z - 0.06), (X1, yy + 0.015, z + 0.01), M['alu'], inn)
    L.returns = []
    for k in range(3):
        o = box_minmax('ret_carrier%d' % k, (-TRAY_W / 2, -0.31 - 0.18, z + 0.016), (TRAY_W / 2, 0.31 - 0.18, z + 0.028),
                       M['tray'], inn, bevel=0.002)
        o.location.x = -2.6 + 2.6 * k
        L.returns.append(o)


def _lights(L, coll):
    c = Vector((-0.5, 0.0, 1.0))
    L.studio = {
        'key': area_light('Key', (-7.0, -10.5, 8.5), c, 7.0, 4.5, 3400, WARM, coll, spread=110),
        'fill': area_light('Fill', (9.5, -9.0, 2.0), c, 7.0, 3.5, 520, (0.93, 0.96, 1.0), coll, spread=140),
        'top': area_light('TopStrip', (-0.5, -2.4, 8.5), c, 12.0, 1.6, 760, (1.0, 0.99, 0.98), coll, spread=90),
        'cyan': area_light('RimCyan', (-5.5, 10.0, 6.5), (-3.0, 0.0, 1.0), 1.8, 7.0, 650, ACCENT_CYAN, coll, spread=60),
        'violet': area_light('RimViolet', (5.0, 10.0, 6.5), (2.0, 0.0, 1.0), 1.8, 7.0, 950, ACCENT_VIOLET, coll, spread=60),
        'back': area_light('Back', (0.0, 7.5, 7.0), c, 12.0, 2.0, 900, (0.96, 0.98, 1.0), coll, spread=90),
        # soft light into the open chambers (cut-away views only)
        'inner': area_light('CutFill', (-1.0, -4.5, 1.3), (-1.0, 0.0, 1.25), 11.0, 0.5, 0.0, (0.95, 0.97, 1.0), coll,
                            spread=70),
    }


def _floor(coll):
    import bmesh
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=1, y_segments=1, size=40.0)
    me = bpy.data.meshes.new('LineFloor')
    bm.to_mesh(me)
    bm.free()
    fl = bpy.data.objects.new('LineFloor', me)
    coll.objects.link(fl)
    fl.is_shadow_catcher = True
    for attr in ('visible_glossy', 'visible_diffuse', 'visible_transmission', 'visible_volume_scatter'):
        setattr(fl, attr, False)
    me.materials.append(mat_pbr('Floor', (0.5, 0.5, 0.5), rough=0.9))


# ------------------------------------------------------------------ animation
def tray_x(k, f):
    """X of tray k (A..F) at frame f."""
    if k == 0:
        x = lerp(-5.42, XS[0], ramp(f, 26, 36.5))
    else:
        x = XS[k]
    x += PITCH * ramp(f, 61, 67)               # one index step (pass 2: 61-67, was 56-63; >= 78 unchanged)
    if k == 2:                                 # tray C reciprocates under the Cu target (stage 5)
        x += 0.2 * math.sin(2 * math.pi * (f - 80) / 22.0) * bump(f, 79, 83, 98, 102)
    return x


CU_X = XS[3]
P_STAR = (0, 0)      # tray C, trailing column, front row: the package the camera dives into


def pkg_world(k, i, j, f, top=False):
    nx, ny = PKG_GRID
    px = (i - (nx - 1) / 2) * PKG_PITCH[0]
    py = (j - (ny - 1) / 2) * PKG_PITCH[1]
    z = TRAY_Z + 0.0075 + (PKG[3] + PKG[2]) * (1.0 if top else 0.5)
    return Vector((tray_x(k, f) + px, py, z))


def cu_exposure(px_local, f):
    """Copper on a package of tray C: integrated deposition rate under the target (stage 5)."""
    if f <= 78:
        return 0.0
    e, g, dt = 0.0, 78.0, 0.5
    while g < f:
        x = tray_x(2, g) + px_local
        e += math.exp(-((x - CU_X) / 0.2) ** 2) * dt * level_sputter(g)
        g += dt
    return smooth(e / 7.0)


def level_sputter(f):
    """Sputter plasmas: on, dimmed while the trays index (61..67; pass 2, frames >= 78 unchanged)."""
    return 1.0 - 0.85 * bump(f, 60.0, 62.0, 66.0, 68.5)


def coat_state(k, f):
    """(clean, sus, cu, cap) of the packages on tray k; cu may be per package (None = computed)."""
    if k == 0:
        return (ramp(f, 68, 76), 0.0, 0.0, 0.0)
    if k == 1:
        return (1.0, 0.0, 0.0, 0.0)
    if k == 2:
        return (1.0, 1.0, None, 0.0)
    if k == 3:
        return (1.0, 1.0, 1.0, 0.0)
    if k == 4:
        return (1.0, 1.0, 1.0, lerp(0.55, 1.0, ramp(f, 40, 63)))
    return (1.0, 1.0, 1.0, 1.0)


def animate(L, f, view):
    # trays and package coating
    for k, (e, pk) in enumerate(L.trays):
        e.location.x = tray_x(k, f)
        cl, su, cu, cp = coat_state(k, f)
        for (i, j, px, py, sub, mo) in pk:
            c = cu if cu is not None else cu_exposure(px, f)
            if k == 2 and (i, j) == P_STAR:
                c *= 0.2          # the package the camera dives into is the next to be coated
            for o in (sub, mo):
                o['clean'], o['sus'], o['cu'], o['cap'] = cl, su, c, cp
    for k, o in enumerate(L.returns):
        o.location.x = -2.6 + 2.6 * k - 0.012 * f
    # entrance door closes behind tray A
    L.door.location.z = 0.19 * (1.0 - ramp(f, 36, 39.5))
    # robot: arm swings back from over the conveyor as the tray leaves
    j1, j2 = L.robot
    j1.rotation_euler.z = math.radians(lerp(-68, -12, ramp(f, 19, 30)))
    j2.rotation_euler.z = math.radians(lerp(-95, -150, ramp(f, 19, 30)))
    # process glows
    heat = bump(f, 38, 45, 58, 62)
    set_ctrl(L.M['heater'], 'CTRL_level', 0.12 + 0.88 * heat)
    L.lights_proc['load'].data.energy = 14.0 * heat
    clean = 1.0 - 0.8 * bump(f, 60.0, 62.0, 66.0, 69.0)
    for m in ('clean_glow',):
        set_ctrl(L.M[m], 'CTRL_level', clean)
    L.lights_proc['clean'].data.energy = 14.0 * clean
    sp = level_sputter(f)
    for m in ('plasma', 'plasma_core', 'plasma_haze'):
        set_ctrl(L.M[m], 'CTRL_level', sp)
    for nm in ('sus1', 'cu', 'sus2'):
        L.lights_proc[nm].data.energy = 24.0 * sp
    # cut-away fill only when the shell is off
    L.studio['inner'].data.energy = 25.0 if view == 'cut' else 0.0
