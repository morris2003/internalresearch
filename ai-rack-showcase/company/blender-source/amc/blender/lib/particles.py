"""Per-frame streak meshes (copied from the approved lincotech particles.py, adapted to lib.common).

No simulation: every streak position is a function of the frame number, so any frame renders on its
own. A streak is a thin bipyramid from its head back along its path; a 'tail' vertex attribute (0 at
the head, 1 at the end) fades emission and alpha, so the direction of travel reads.
"""
import math

import bmesh
import bpy
from mathutils import Vector

from lib import common as C

RING = 6


def mat_streak(name, color, strength, core=(1.0, 1.0, 1.0), body=None):
    """Emissive streak; `body` (linear rgb) adds an opaque-ish diffuse body so it reads on light pages."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = C.ctrl(nt, 'CTRL_level', 1.0)
    at = N.new('ShaderNodeAttribute')
    at.attribute_type = 'GEOMETRY'
    at.attribute_name = 'tail'
    head = C.mnode(nt, 'SUBTRACT', 1.0, at.outputs['Fac'], clamp=True)
    w = C.mnode(nt, 'POWER', head, 1.8)
    mix = N.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.inputs['A'].default_value = (*color, 1)
    mix.inputs['B'].default_value = (*core, 1)
    L.new(C.mnode(nt, 'POWER', head, 6.0), mix.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mix.outputs['Result'], em.inputs['Color'])
    L.new(C.mnode(nt, 'MULTIPLY', w, strength), em.inputs['Strength'])
    surf = em.outputs[0]
    if body is not None:
        p = N.new('ShaderNodeBsdfPrincipled')
        p.inputs['Base Color'].default_value = (*body, 1)
        p.inputs['Roughness'].default_value = 0.3
        ad = N.new('ShaderNodeAddShader')
        L.new(p.outputs[0], ad.inputs[0])
        L.new(em.outputs[0], ad.inputs[1])
        surf = ad.outputs[0]
    tr = N.new('ShaderNodeBsdfTransparent')
    sh = N.new('ShaderNodeMixShader')
    L.new(C.mnode(nt, 'MULTIPLY', C.mnode(nt, 'POWER', head, 0.9), lvl, clamp=True), sh.inputs['Fac'])
    L.new(tr.outputs[0], sh.inputs[1])
    L.new(surf, sh.inputs[2])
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
        p = Vector(p)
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


def life(f, f_on, T, phase):
    """Age 0..1 of a particle in its current cycle, or None while not yet emitted."""
    t = f - f_on + phase
    if t < 0:
        return None
    c = math.floor(t / T)
    start = f_on - phase + c * T
    if start < f_on - 1e-6:
        return None
    return (t - c * T) / T


def envelope(age, a=0.12, b=0.1):
    return C.smoothstep(age / a) * C.smoothstep((1.0 - age) / b)
