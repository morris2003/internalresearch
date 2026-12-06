"""Close-ups: the hero package (five-face film, layer stack at a cut corner) and the
old-vs-new board (stamped metal can lifting off the conformally shielded package).

Both sets share one package at HERO_O, 13x the size of a package on the line's trays, so
the chamber -> package dissolve can match the line camera (scene.cam_close).

Film (illustration, thickness exaggerated by orders of magnitude): SUS seed, thick Cu,
SUS cap over the top face and the four sidewalls down to the substrate edge, where it meets
the exposed ground layer; the bottom stays on the tape. Top : side thickness = 3 : 1.
"""
import math
import random

import bpy
from mathutils import Vector

import common as cm
from common import box_minmax, mat_pbr

K = 13.0
HERO_O = Vector((40.0, 0.0, 0.0))
PX, PY = 0.65, 0.5             # half footprint
H_SUB, H_MOLD = 0.10, 0.36
H = H_SUB + H_MOLD
HERO_C = HERO_O + Vector((0, 0, H / 2))
# (name, top thickness, side thickness)
LAYERS = [('sus1', 0.016, 0.0055), ('cu', 0.075, 0.025), ('sus2', 0.02, 0.0068)]
NOTCH = (0.42, 0.34)           # corner cut at the (-x, -y) corner, the one facing the camera
EPS = 0.0005
TAPE = (1.75, 1.4)

# frame schedule (stage 6/7)
GROW = {'sus1': (114, 118), 'cu': (117, 124), 'sus2': (123, 127)}
CUT = (126, 132)               # the corner is carved away (a section that grows inward)
CAN_LIFT = (142, 152)
CAN_FADE = (151, 156)

CLOSE_KEYS = [
    (112, tuple(HERO_C), -24.0, 26.0, 0.30 * K, 40.0),
    (121, tuple(HERO_C + Vector((0, 0, 0.0))), -32.0, 25.0, 3.75, 40.0),
    (130, tuple(HERO_C + Vector((-0.24, -0.18, 0.03))), -38.0, 21.0, 2.75, 40.0),
    (133, tuple(HERO_C + Vector((-0.24, -0.18, 0.03))), -39.0, 21.0, 2.7, 40.0),
    (141, tuple(HERO_O + Vector((0.05, 0.0, 0.42))), -38.0, 29.0, 7.4, 40.0),
    (150, tuple(HERO_O + Vector((0.05, 0.0, 0.6))), -31.0, 26.0, 7.7, 40.0),
    (159, tuple(HERO_O + Vector((0.05, 0.0, 0.45))), -27.0, 25.0, 7.2, 40.0),
    (165, tuple(HERO_O + Vector((0.05, 0.0, 0.42))), -26.0, 25.0, 7.1, 40.0),
]


class Close:
    pass


def cum(n):
    """Cumulative (top, side) film after the first n layers."""
    t = sum(l[1] for l in LAYERS[:n])
    s = sum(l[2] for l in LAYERS[:n])
    return t, s


def film_mat(name, color, rough, metal=1.0, fade=False):
    """Deposited film: coverage front (CTRL_cov 0..1) sweeps from the top edge down the sidewalls."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = cm.principled(N, color, metal=metal, rough=rough)
    cm.noise_rough(N, L, p, rough, 0.012, 18.0)
    cov = cm.ctrl(nt, 'CTRL_cov', 1.0)
    alpha = cm.ctrl(nt, 'CTRL_alpha', 1.0)
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Position'], sep.inputs[0])
    depth = cm.mnode(N, L, 'DIVIDE', cm.mnode(N, L, 'SUBTRACT', HERO_O.z + H, sep.outputs['Z']), H)
    s = 0.25
    front = cm.mnode(N, L, 'SUBTRACT', cm.mnode(N, L, 'MULTIPLY', cov, 1.0 + s), depth)
    mask = cm.mnode(N, L, 'DIVIDE', front, s, clamp_=True)
    mask = cm.mnode(N, L, 'MULTIPLY', mask, alpha, clamp_=True)
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mask, mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(p.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def soft_plane_mat(name, color, hx, hy, rough=0.35, coat=0.4, edge=0.45):
    """Plane that fades out toward its rectangular border (tape / soft studio floor)."""
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = cm.principled(N, color, rough=rough, coat=coat)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    ax = cm.mnode(N, L, 'DIVIDE', cm.mnode(N, L, 'ABSOLUTE', sep.outputs['X']), hx)
    ay = cm.mnode(N, L, 'DIVIDE', cm.mnode(N, L, 'ABSOLUTE', sep.outputs['Y']), hy)
    r = cm.mnode(N, L, 'POWER', cm.mnode(N, L, 'ADD', cm.mnode(N, L, 'POWER', ax, 4.0), cm.mnode(N, L, 'POWER', ay, 4.0)), 0.25)
    mr = N.new('ShaderNodeMapRange')
    mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = 1.0 - edge
    mr.inputs['From Max'].default_value = 1.0
    mr.inputs['To Min'].default_value = 1.0
    mr.inputs['To Max'].default_value = 0.0
    L.new(r, mr.inputs['Value'])
    alpha = cm.ctrl(nt, 'CTRL_alpha', 1.0)
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(cm.mnode(N, L, 'MULTIPLY', mr.outputs['Result'], alpha), mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(p.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def box_at(name, lo, hi, mat, coll, origin):
    """Box from local lo..hi with the object origin at `origin` (local (0,0,0)), so scaling the
    object grows it from its base."""
    from mathutils import Matrix
    ob = box_minmax(name, lo, hi, mat, coll)
    ob.data.transform(Matrix.Translation(ob.location))
    ob.location = origin
    return ob


def boolean(ob, cutter, op='DIFFERENCE', name='bool'):
    md = ob.modifiers.new(name, 'BOOLEAN')
    md.operation = op
    md.solver = 'EXACT'
    md.object = cutter
    return md


def hidden_box(name, lo, hi, coll):
    ob = box_minmax(name, lo, hi, None, coll)
    ob.hide_render = True
    ob.hide_viewport = True
    ob.display_type = 'WIRE'
    return ob


def build(scene):
    c = Close()
    cp = cm.collection('PKG')
    ch = cm.collection('HERO')
    cb = cm.collection('BOARD')
    cl = cm.collection('CLOSE_LIGHTS')
    cfx = cm.collection('HERO_FX')
    cut_c = cm.collection('CLOSE_CUTTERS')
    cut_c.hide_render = True
    O = HERO_O
    M = c.M = {}
    M['mold'] = mat_pbr('Hero mould', (0.016, 0.017, 0.019), rough=0.55, spec=0.4, bump=0.12, noise_scale=420.0,
                        bump_dist=0.0012, rough_var=0.06)
    M['sub'] = mat_pbr('Hero substrate', (0.025, 0.11, 0.05), rough=0.34, coat=0.6, coat_rough=0.1)
    M['ground'] = mat_pbr('Ground layer', (0.95, 0.6, 0.42), metal=1.0, rough=0.25)
    M['sus1'] = film_mat('Film SUS seed', (0.60, 0.61, 0.63), 0.3)
    M['cu'] = film_mat('Film Cu', (0.95, 0.58, 0.40), 0.28)
    M['sus2'] = film_mat('Film SUS cap', (0.62, 0.63, 0.65), 0.38)
    M['tape'] = soft_plane_mat('Hero tape', (0.10, 0.14, 0.19), TAPE[0], TAPE[1], rough=0.5, coat=0.0, edge=0.6)
    cm.set_ctrl(M['tape'], 'CTRL_alpha', 0.62)   # translucent film: reads on both page themes

    cutter = box_at('notch_cutter', (0, 0, 0), (1, 1, 2), None, cut_c, O + Vector((-PX - 1, -PY - 1, -0.5)))
    cutter.hide_render = cutter.hide_viewport = True
    c.cutter = cutter
    c.cut_mods = []
    # substrate, ground layer, mould
    sub0 = box_minmax('hero_sub0', O + Vector((-PX, -PY, 0)), O + Vector((PX, PY, 0.045)), M['sub'], cp)
    sub1 = box_minmax('hero_sub1', O + Vector((-PX, -PY, 0.058)), O + Vector((PX, PY, H_SUB)), M['sub'], cp)
    gnd = box_minmax('hero_ground', O + Vector((-PX - 0.0012, -PY - 0.0012, 0.045)),
                     O + Vector((PX + 0.0012, PY + 0.0012, 0.058)), M['ground'], cp)
    mold = box_minmax('hero_mold', O + Vector((-PX, -PY, H_SUB)), O + Vector((PX, PY, H)), M['mold'], cp,
                      bevel=0.004)
    for ob in (sub0, sub1, gnd, mold):
        c.cut_mods.append(boolean(ob, cutter, name='notch'))
        ob.modifiers.move(len(ob.modifiers) - 1, 0)
    # a die and a passive inside the mould, cut by the same section (their cutter sits 1.5 mm
    # further out, so their cut faces lie just in front of the mould's and never z-fight)
    M['die'] = mat_pbr('Silicon die', (0.10, 0.11, 0.14), metal=0.4, rough=0.25)
    M['die_top'] = mat_pbr('Die pad', (0.75, 0.6, 0.35), metal=1.0, rough=0.3)
    cutter2 = box_at('notch_cutter2', (0, 0, 0), (1, 1, 2), None, cut_c, O + Vector((-PX - 1, -PY - 1, -0.5)))
    cutter2.hide_render = cutter2.hide_viewport = True
    c.cutter2 = cutter2
    die = box_minmax('hero_die', O + Vector((-PX + 0.16, -PY + 0.14, H_SUB + 0.035)),
                     O + Vector((-PX + 0.82, -PY + 0.68, H_SUB + 0.115)), M['die'], cp)
    bump_ = box_minmax('hero_bumps', O + Vector((-PX + 0.2, -PY + 0.18, H_SUB)),
                       O + Vector((-PX + 0.78, -PY + 0.64, H_SUB + 0.035)), M['die_top'], cp)
    cap = box_minmax('hero_passive', O + Vector((-PX + 0.95, -PY + 0.12, H_SUB)),
                     O + Vector((-PX + 1.15, -PY + 0.26, H_SUB + 0.1)), M['die_top'], cp)
    for ob in (die, bump_, cap):
        c.cut_mods.append(boolean(ob, cutter2, name='notch'))
    # film layers: outer box (scaled while growing) minus the box of the layer below
    c.layers = []
    for n, (nm, T, S) in enumerate(LAYERS):
        t0, s0 = cum(n)
        t1, s1 = cum(n + 1)
        outer = box_at('film_' + nm, (-PX - s1, -PY - s1, 0), (PX + s1, PY + s1, H + t1), M[nm], cp, O)
        inner = hidden_box('film_in_' + nm, O + Vector((-PX - s0 + EPS, -PY - s0 + EPS, -0.2)),
                           O + Vector((PX + s0 - EPS, PY + s0 - EPS, H + t0 - EPS)), cut_c)
        boolean(outer, inner, name='shell')
        c.cut_mods.append(boolean(outer, cutter, name='notch'))
        c.layers.append((nm, outer, (t0, s0), (t1, s1)))
    # tape under the package (hero only)
    tp = box_at('hero_tape', (-TAPE[0], -TAPE[1], -0.012), (TAPE[0], TAPE[1], 0.0), M['tape'], ch, O)
    c.tape = tp
    _neighbours(c, ch)
    _board(c, cb)
    _close_lights(c, cl)
    _hero_fx(c, cfx)
    return c


def _chunk_args(k):
    return {'sus1': ((0.62, 0.63, 0.65), 0.26), 'cu': ((0.95, 0.60, 0.43), 0.24), 'sus2': ((0.66, 0.67, 0.69), 0.22)}[k]


def _fade_copy(src):
    m = src.copy()
    m.name = src.name + ' chunk'
    nt = m.node_tree
    N, L = nt.nodes, nt.links
    out = next(n for n in N if n.type == 'OUTPUT_MATERIAL')
    s = out.inputs['Surface'].links[0].from_socket
    a = cm.ctrl(nt, 'CTRL_alpha', 1.0)
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(a, mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(s, mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def _neighbours(c, coll):
    """Two neighbouring packages on the tape, half out of the light (context, they fade with the tape)."""
    c.neigh = []


def _board(c, coll):
    O = HERO_O
    M = c.M
    M['pcb'] = mat_pbr('PCB', (0.018, 0.13, 0.05), rough=0.3, coat=0.8, coat_rough=0.08)
    M['pad'] = mat_pbr('Pad', (0.85, 0.72, 0.5), metal=1.0, rough=0.25)
    M['cap_body'] = mat_pbr('MLCC body', (0.34, 0.27, 0.18), rough=0.5)
    M['cap_end'] = mat_pbr('MLCC end', (0.70, 0.71, 0.72), metal=1.0, rough=0.3)
    M['ic'] = mat_pbr('IC body', (0.02, 0.021, 0.024), rough=0.5)
    M['can'] = mat_pbr('Shield can', (0.20, 0.205, 0.215), metal=1.0, rough=0.36, rough_var=0.05,
                       noise_scale=30.0, fade=True)
    M['solder'] = mat_pbr('Solder', (0.72, 0.73, 0.75), metal=1.0, rough=0.18, fade=True)
    M['floor'] = mat_pbr('Close floor', (0.5, 0.5, 0.5), rough=0.9)
    bw, bd = 2.0, 1.45
    box_minmax('pcb', O + Vector((-bw, -bd, -0.12)), O + Vector((bw, bd, 0.0)), M['pcb'], coll, bevel=0.02)
    rnd = random.Random(4)
    spots = [(1.45, 0.95), (1.45, 0.55), (1.45, -0.6), (-1.5, 0.95), (-1.5, -0.9), (0.2, 1.15), (-0.5, -1.15), (1.0, -1.15)]
    for k, (x, y) in enumerate(spots):
        rot = (k % 2 == 0)
        L, W, Hh = (0.24, 0.12, 0.12)
        if rot:
            L, W = W, L
        box_minmax('mlcc%d' % k, O + Vector((x - L / 2 + 0.03 * (not rot), y - W / 2 + 0.03 * rot, 0)),
                   O + Vector((x + L / 2 - 0.03 * (not rot), y + W / 2 - 0.03 * rot, Hh)), M['cap_body'], coll, bevel=0.01)
        for sgn in (-1, 1):
            if rot:
                lo = (x - W / 2, y + sgn * L / 2 - (0.04 if sgn > 0 else 0), 0)
                hi = (x + W / 2, y + sgn * L / 2 + (0.0 if sgn > 0 else 0.04), Hh + 0.002)
                lo = (x - W / 2, min(y + sgn * L / 2, y + sgn * (L / 2 - 0.04)), 0)
                hi = (x + W / 2, max(y + sgn * L / 2, y + sgn * (L / 2 - 0.04)), Hh + 0.002)
            else:
                lo = (min(x + sgn * L / 2, x + sgn * (L / 2 - 0.04)), y - W / 2, 0)
                hi = (max(x + sgn * L / 2, x + sgn * (L / 2 - 0.04)), y + W / 2, Hh + 0.002)
            box_minmax('mlcc_end', O + Vector(lo), O + Vector(hi), M['cap_end'], coll, bevel=0.008)
    box_minmax('qfn', O + Vector((-1.75, 0.05, 0)), O + Vector((-1.25, 0.55, 0.09)), M['ic'], coll, bevel=0.01)
    for k in range(4):
        x = (-bw + 0.15) if k < 2 else (bw - 0.15)
        y = (-bd + 0.15) if k % 2 == 0 else (bd - 0.15)
        cm.cyl('hole%d' % k, 0.07, 0.004, O + Vector((x, y, 0.002)), 'Z', M['pad'], coll, verts=24)
    # the stamped can (old way), over the package
    can = bpy.data.objects.new('can', None)
    coll.objects.link(can)
    can.location = O
    cx, cy, cz, t = 0.88, 0.73, 0.74, 0.03
    parts = [((-cx, -cy, cz - t), (cx, cy, cz)),
             ((-cx, -cy, 0.0), (cx, -cy + t, cz - t)), ((-cx, cy - t, 0.0), (cx, cy, cz - t)),
             ((-cx, -cy + t, 0.0), (-cx + t, cy - t, cz - t)), ((cx - t, -cy + t, 0.0), (cx, cy - t, cz - t))]
    for k, (lo, hi) in enumerate(parts):
        ob = box_minmax('can_wall%d' % k, lo, hi, M['can'], coll, bevel=0.012)
        ob.parent = can
    ob = box_minmax('can_emboss', (-cx + 0.18, -cy + 0.18, cz), (cx - 0.18, cy - 0.18, cz + 0.012), M['can'], coll, bevel=0.008)
    ob.parent = can
    # feet tabs soldered to the board
    for k, (x, y, sx, sy) in enumerate([(-0.45, -cy, 0.16, 0.07), (0.45, -cy, 0.16, 0.07), (-0.45, cy, 0.16, 0.07),
                                        (0.45, cy, 0.16, 0.07), (-cx, 0.0, 0.07, 0.18), (cx, 0.0, 0.07, 0.18)]):
        ox = (x > 0) - (x < 0) if abs(x) == cx else 0
        oy = (y > 0) - (y < 0) if abs(y) == cy else 0
        lo = (x - sx / 2 + ox * 0.03, y - sy / 2 + oy * 0.03, 0.0)
        hi = (x + sx / 2 + ox * 0.03, y + sy / 2 + oy * 0.03, 0.012)
        ob = box_minmax('can_foot%d' % k, lo, hi, M['can'], coll, bevel=0.004)
        ob.parent = can
        ob = box_minmax('can_solder%d' % k, (lo[0] - 0.012, lo[1] - 0.012, 0.0), (hi[0] + 0.012, hi[1] + 0.012, 0.02),
                        M['solder'], coll, bevel=0.009)
        ob.parent = can
    c.can = can
    # soft contact shadow under the board
    fl = box_minmax('close_floor', O + Vector((-6, -6, -0.122)), O + Vector((6, 6, -0.12)), M['floor'], coll)
    fl.is_shadow_catcher = True
    for attr in ('visible_glossy', 'visible_diffuse', 'visible_transmission', 'visible_volume_scatter'):
        setattr(fl, attr, False)


def _close_lights(c, coll):
    t = HERO_C
    O = HERO_O
    floor = bpy.data.objects.get('close_floor')
    not_floor = bpy.data.collections.new('NotCloseFloor')
    not_floor.objects.link(floor)
    for co in not_floor.collection_objects:
        co.light_linking.link_state = 'EXCLUDE'
    c.lights = {
        'key': cm.area_light('CKey', O + Vector((-4.6, -3.6, 3.4)), t, 3.2, 2.2, 230.0, cm.WARM, coll, spread=120),
        'fill': cm.area_light('CFill', O + Vector((4.6, -3.4, 1.6)), t, 3.0, 2.0, 55.0, (0.93, 0.96, 1.0), coll, spread=140),
        'top': cm.area_light('CTop', O + Vector((1.4, 1.6, 5.0)), t, 4.0, 1.4, 26.0, (1, 1, 1), coll, spread=100),
        'section': cm.area_light('CSection', O + Vector((-2.6, -2.2, 1.0)), O + Vector((-PX + 0.3, -PY + 0.25, 0.25)),
                                 1.2, 1.2, 0.0, (1.0, 0.98, 0.96), coll, spread=120),
        'cyan': cm.area_light('CRimCyan', O + Vector((-3.6, 4.0, 2.4)), t, 0.8, 3.0, 200.0, cm.ACCENT_CYAN, coll, spread=70),
        'violet': cm.area_light('CRimViolet', O + Vector((3.8, 3.6, 2.6)), t, 0.8, 3.0, 260.0, cm.ACCENT_VIOLET, coll, spread=70),
        'depo': cm.area_light('CDepo', O + Vector((0, 0, 2.6)), t, 2.6, 2.0, 0.0, (0.66, 0.5, 1.0), coll, spread=120),
    }
    # the coloured rims and the deposition glow stay off the tape (no hot glare beside the package)
    not_tape = bpy.data.collections.new('NotTape')
    not_tape.objects.link(bpy.data.objects['hero_tape'])
    for co in not_tape.collection_objects:
        co.light_linking.link_state = 'EXCLUDE'
    for k in ('cyan', 'violet', 'depo'):
        c.lights[k].light_linking.receiver_collection = not_tape
    # the board's shadow catcher only sees the soft overhead light: one calm contact shadow
    for k, l in c.lights.items():
        if k in ('cyan', 'violet', 'depo'):
            not_tape.objects.link(floor)
            for co in not_tape.collection_objects:
                co.light_linking.link_state = 'EXCLUDE'
            break
    for k, l in c.lights.items():
        if k not in ('top', 'cyan', 'violet', 'depo'):
            l.light_linking.receiver_collection = not_floor


# ------------------------------------------------------------------ hero atoms
N_HERO = 120


def _hero_fx(c, coll):
    import particles as pt
    c.atom_sus_m = pt.mat_streak('Hero SUS atoms', (0.45, 0.58, 1.0), 6.0, core=(0.9, 0.95, 1.0))
    c.atom_cu_m = pt.mat_streak('Hero Cu atoms', (1.0, 0.45, 0.18), 7.0, core=(1.0, 0.72, 0.45))
    c.atoms_sus = pt.streak_object('hero_sus_atoms', c.atom_sus_m, coll)
    c.atoms_cu = pt.streak_object('hero_cu_atoms', c.atom_cu_m, coll)
    c.atom_p = []
    O = HERO_O
    for i in range(N_HERO):
        rnd = random.Random(9000 + i)
        r = rnd.random()
        if r < 0.62:     # top face
            p1 = O + Vector((rnd.uniform(-PX, PX), rnd.uniform(-PY, PY), H + 0.06))
            p0 = p1 + Vector((rnd.gauss(0, 0.5), rnd.gauss(0, 0.4), 2.4))
        else:            # a sidewall, arriving at a slant
            side = rnd.choice(((-1, 0), (1, 0), (0, -1), (0, 1)))
            z = rnd.uniform(0.02, H)
            if side[0]:
                p1 = O + Vector((side[0] * (PX + 0.03), rnd.uniform(-PY, PY), z))
            else:
                p1 = O + Vector((rnd.uniform(-PX, PX), side[1] * (PY + 0.03), z))
            p0 = p1 + Vector((side[0] * rnd.uniform(0.9, 1.5), side[1] * rnd.uniform(0.9, 1.5), 2.4))
        T = rnd.uniform(5.0, 8.0)
        c.atom_p.append((p0, p1, T, rnd.uniform(0, T), 109.0 + 4.0 * i / N_HERO, rnd.uniform(0.8, 1.2)))


def hero_fx(c, f):
    import particles as pt
    sus = cm.bump(f, 110, 113, 116.5, 118) + cm.bump(f, 122.5, 124, 126, 128)
    cuv = cm.bump(f, 116.5, 118, 122.5, 124)
    cm.set_ctrl(c.atom_sus_m, 'CTRL_level', sus)
    cm.set_ctrl(c.atom_cu_m, 'CTRL_level', cuv)
    on = f > 108 and f < 129
    c.atoms_sus.hide_render = not (on and sus > 0.001)
    c.atoms_cu.hide_render = not (on and cuv > 0.001)
    st = []
    if on:
        for (p0, p1, T, ph, f_on, s) in c.atom_p:
            age = pt.life(0, f, f_on, T, ph)
            if age is None:
                continue
            e = pt.envelope(age, 0.15, 0.08)
            d = p1 - p0
            st.append((p0 + d * age, d.normalized(), 0.17 * s * e, 0.0085 * s * e))
    pt.write_streaks(c.atoms_sus, st)
    pt.write_streaks(c.atoms_cu, st)
    c.lights['depo'].data.energy = 60.0 * max(sus, cuv)


# ------------------------------------------------------------------ animation
def growth(nm, f):
    a, b = GROW[nm]
    return cm.ramp(f, a, b)


def animate(c, f, view):
    board = view == 'board'
    for (nm, ob, (t0, s0), (t1, s1)) in c.layers:
        g = 1.0 if board else growth(nm, f)
        cov = 1.0 if board else cm.ramp(f, GROW[nm][0], GROW[nm][0] + 0.6 * (GROW[nm][1] - GROW[nm][0]))
        tt, ss = t0 + (t1 - t0) * g, s0 + (s1 - s0) * g
        ob.scale = ((PX + ss) / (PX + s1), (PY + ss) / (PY + s1), (H + tt) / (H + t1))
        ob.hide_render = g < 0.02
        cm.set_ctrl(c.M[nm], 'CTRL_cov', cov)
    u = 0.0 if board else cm.ramp(f, *CUT)
    tot = cum(len(LAYERS))[1]
    xc = -PX - tot - 0.02 + (NOTCH[0] + tot + 0.02) * u
    yc = -PY - tot - 0.02 + (NOTCH[1] + tot + 0.02) * u
    co = c.cutter.location
    c.cutter.scale = (HERO_O.x + xc - co.x, HERO_O.y + yc - co.y, 1.0)
    c.cutter2.scale = (HERO_O.x + xc - 0.0015 - co.x, HERO_O.y + yc - 0.0015 - co.y, 1.0)
    for md in c.cut_mods:
        md.show_render = md.show_viewport = u > 0.002
    c.lights['section'].data.energy = 180.0 * u
    # can (board view)
    lift = cm.ramp(f, *CAN_LIFT)
    c.can.location = HERO_O + Vector((0.0, 0.0, 1.05 * lift))
    fade = 1.0 - cm.ramp(f, *CAN_FADE)
    cm.set_ctrl(c.M['can'], 'CTRL_alpha', fade)
    cm.set_ctrl(c.M['solder'], 'CTRL_alpha', fade)
    for ob in c.can.children:
        ob.hide_render = fade <= 0.001
    if not board:
        hero_fx(c, f)
    else:
        c.atoms_sus.hide_render = c.atoms_cu.hide_render = True
        c.lights['depo'].data.energy = 0.0
