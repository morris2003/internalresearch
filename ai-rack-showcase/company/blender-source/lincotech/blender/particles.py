"""Sputter particles as per-frame streak meshes (no simulation: every position is a function of
the frame number, so any frame renders on its own).

A streak is a thin bipyramid from its head (where the particle is now) back along its path;
a 'tail' vertex attribute (0 at the head, 1 at the end) fades emission and alpha, so the
direction of travel reads: metal atoms fall from the target with their tails up, argon ions
rise into the target with their tails down.
"""
import math
import random

import bpy
import bmesh
from mathutils import Vector

import common as cm
import line as ln

RING = 6


def mat_streak(name, color, strength, core=(1.0, 1.0, 1.0)):
    m = bpy.data.materials.new(name)
    nt, N, L = cm._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = cm.ctrl(nt, 'CTRL_level', 1.0)
    at = N.new('ShaderNodeAttribute')
    at.attribute_type = 'GEOMETRY'
    at.attribute_name = 'tail'
    head = cm.mnode(N, L, 'SUBTRACT', 1.0, at.outputs['Fac'], clamp_=True)
    w = cm.mnode(N, L, 'POWER', head, 1.8)
    # hot white core at the head, colour toward the tail
    mix = N.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.inputs['A'].default_value = (*color, 1)
    mix.inputs['B'].default_value = (*core, 1)
    L.new(cm.mnode(N, L, 'POWER', head, 6.0), mix.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mix.outputs['Result'], em.inputs['Color'])
    L.new(cm.mnode(N, L, 'MULTIPLY', w, strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    sh = N.new('ShaderNodeMixShader')
    L.new(cm.mnode(N, L, 'MULTIPLY', cm.mnode(N, L, 'POWER', head, 0.9), lvl, clamp_=True), sh.inputs['Fac'])
    L.new(tr.outputs[0], sh.inputs[1])
    L.new(em.outputs[0], sh.inputs[2])
    L.new(sh.outputs[0], out.inputs['Surface'])
    return m


def streak_object(name, mat, coll):
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    me.materials.append(mat)
    ob.visible_shadow = False
    ob.visible_diffuse = False
    ob.visible_glossy = False
    return ob


def write_streaks(ob, streaks):
    """streaks: list of (head Vector, unit direction of travel, length, radius)."""
    me = ob.data
    bm = bmesh.new()
    tails = []
    for (p, d, l, r) in streaks:
        if l <= 1e-6 or r <= 1e-7:
            continue
        d = Vector(d).normalized()
        a = d.orthogonal().normalized()
        b = d.cross(a)
        tip = bm.verts.new(p + d * r * 0.6)
        tails.append(0.0)
        ring = []
        for k in range(RING):
            t = 2 * math.pi * k / RING
            ring.append(bm.verts.new(p - d * (l * 0.1) + (a * math.cos(t) + b * math.sin(t)) * r))
            tails.append(0.1)
        end = bm.verts.new(p - d * l)
        tails.append(1.0)
        for k in range(RING):
            bm.faces.new((tip, ring[k], ring[(k + 1) % RING]))
            bm.faces.new((ring[(k + 1) % RING], ring[k], end))
    me.clear_geometry()
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    at = me.attributes.get('tail') or me.attributes.new('tail', 'FLOAT', 'POINT')
    if len(tails):
        at.data.foreach_set('value', tails)
    me.update()


def life(i, f, f_on, T, phase):
    """Age 0..1 of particle i in its current cycle, or None while not yet emitted."""
    t = f - f_on + phase
    if t < 0:
        return None
    c = math.floor(t / T)
    start = f_on - phase + c * T
    if start < f_on - 1e-6:          # the cycle began before the source switched on
        return None
    return (t - c * T) / T


def envelope(age, a=0.12, b=0.1):
    return cm.smooth(age / a) * cm.smooth((1.0 - age) / b)


# ------------------------------------------------------------------ line (Cu chamber)
class FX:
    pass


N_ATOMS, N_IONS = 160, 40
FX_ON = 79.0


def ring_point(rnd, xc, length=0.68, width=0.26):
    """Random point on the racetrack (where the plasma is densest)."""
    a, rr = length / 2 - width / 2, width / 2
    per = 4 * a + math.pi * 2 * rr
    s = rnd.random() * per
    if s < 2 * a:
        x, y = -a + s, -rr
    elif s < 2 * a + math.pi * rr:
        t = (s - 2 * a) / rr - math.pi / 2
        x, y = a + rr * math.cos(t), rr * math.sin(t)
    elif s < 4 * a + math.pi * rr:
        x, y = a - (s - 2 * a - math.pi * rr), rr
    else:
        t = (s - 4 * a - math.pi * rr) / rr + math.pi / 2
        x, y = -a + rr * math.cos(t), rr * math.sin(t)
    return xc + x + rnd.gauss(0, 0.012), y + rnd.gauss(0, 0.012)


def build_line_fx(line):
    coll = cm.collection('LINE_FX')
    fx = FX()
    fx.atom_mat = mat_streak('Cu atoms', (1.0, 0.42, 0.16), 3.2, core=(1.0, 0.78, 0.55))
    fx.ion_mat = mat_streak('Ar ions', (0.50, 0.26, 1.0), 7.0, core=(0.70, 0.55, 1.0))
    fx.atoms = streak_object('cu_atoms', fx.atom_mat, coll)
    fx.ions = streak_object('ar_ions', fx.ion_mat, coll)
    xc = ln.CU_X
    fx.atom_p, fx.ion_p = [], []
    for i in range(N_ATOMS):
        rnd = random.Random(1000 + i)
        x0, y0 = ring_point(rnd, xc)
        x1 = max(xc - 0.47, min(xc + 0.47, x0 * 1.15 - xc * 0.15 + rnd.gauss(0, 0.1)))
        y1 = max(-0.28, min(0.28, y0 * 1.3 + rnd.gauss(0, 0.07)))
        T = rnd.uniform(7.0, 11.0)
        fx.atom_p.append((Vector((x0, y0, ln.TGT_Z - 0.004)), Vector((x1, y1, ln.TAPE_TOP + 0.036)), T,
                          rnd.uniform(0, T), FX_ON + 7.0 * i / N_ATOMS, rnd.uniform(0.8, 1.2)))
    for i in range(N_IONS):
        rnd = random.Random(5000 + i)
        x0, y0 = ring_point(rnd, xc)
        z0 = ln.TGT_Z - rnd.uniform(0.1, 0.2)
        T = rnd.uniform(3.0, 4.5)
        fx.ion_p.append((Vector((x0, y0, z0)), Vector((x0 + rnd.gauss(0, 0.004), y0, ln.TGT_Z - 0.002)), T,
                         rnd.uniform(0, T), FX_ON + 5.0 * i / N_IONS, rnd.uniform(0.8, 1.2)))
    return fx


def animate_line_fx(fx, line, f):
    lvl = ln.level_sputter(f) * cm.ramp(f, FX_ON - 2, FX_ON + 4)
    on = f >= FX_ON - 1
    fx.atoms.hide_render = fx.ions.hide_render = not on
    if not on:
        return
    cm.set_ctrl(fx.atom_mat, 'CTRL_level', lvl)
    cm.set_ctrl(fx.ion_mat, 'CTRL_level', lvl)
    st = []
    for (p0, p1, T, ph, f_on, s) in fx.atom_p:
        age = life(0, f, f_on, T, ph)
        if age is None:
            continue
        e = envelope(age)
        d = (p1 - p0)
        st.append((p0 + d * age, d.normalized(), 0.075 * s * e, 0.0028 * s * e))
    write_streaks(fx.atoms, st)
    st = []
    for (p0, p1, T, ph, f_on, s) in fx.ion_p:
        age = life(0, f, f_on, T, ph)
        if age is None:
            continue
        a2 = age * age                       # accelerating toward the target
        e = envelope(age, 0.15, 0.06)
        d = (p1 - p0)
        st.append((p0 + d * a2, d.normalized(), 0.07 * s * e * (0.35 + age), 0.0034 * s * e))
    write_streaks(fx.ions, st)
