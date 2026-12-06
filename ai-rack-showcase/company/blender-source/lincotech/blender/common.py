"""Shared helpers for the blender3 CORONA process animation: easing, materials, primitives, lights.

Everything here is plain bpy/bmesh with no scene state, so every module can import it.
"""
import math

import bpy
import bmesh
from mathutils import Vector

ACCENT_CYAN = (0.27, 0.80, 0.85)      # #8ce6ed, roughly linear
ACCENT_VIOLET = (0.58, 0.47, 1.00)    # #c9b7ff, roughly linear
WARM = (1.0, 0.962, 0.925)


# ------------------------------------------------------------------ easing
def clamp(x, a=0.0, b=1.0):
    return a if x < a else (b if x > b else x)


def smootherstep(t):
    t = clamp(t)
    return t * t * t * (t * (t * 6 - 15) + 10)


def smooth(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def ramp(f, a, b):
    """Eased 0..1 between frames a and b (zero speed at both ends)."""
    if b <= a:
        return 1.0 if f >= b else 0.0
    return smootherstep((f - a) / (b - a))


def bump(f, a, b, c, d):
    """0 before a, eased up to 1 by b, 1 until c, eased down to 0 by d."""
    return ramp(f, a, b) * (1.0 - ramp(f, c, d))


def lerp(a, b, t):
    return a + (b - a) * t


def vlerp(a, b, t):
    return Vector(a).lerp(Vector(b), t)


# ------------------------------------------------------------------ collections
def collection(name, parent=None):
    c = bpy.data.collections.get(name)
    if c is None:
        c = bpy.data.collections.new(name)
        (parent or bpy.context.scene.collection).children.link(c)
    return c


def link(ob, coll):
    for c in list(ob.users_collection):
        c.objects.unlink(ob)
    coll.objects.link(ob)
    return ob


# ------------------------------------------------------------------ materials
def _nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return nt, nt.nodes, nt.links


def ctrl(nt, name, value):
    """A Value node the frame handler animates (found again by name)."""
    n = nt.nodes.new('ShaderNodeValue')
    n.name = n.label = name
    n.outputs[0].default_value = value
    return n.outputs[0]


def set_ctrl(mat, name, value):
    mat.node_tree.nodes[name].outputs[0].default_value = float(value)


def mnode(N, L, op, a, b=None, clamp_=False):
    n = N.new('ShaderNodeMath')
    n.operation = op
    n.use_clamp = clamp_
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            L.new(v, n.inputs[i])
    return n.outputs[0]


def principled(N, color, metal=0.0, rough=0.5, spec=0.5, coat=0.0, coat_rough=0.08,
               emission=None, strength=0.0, aniso=0.0):
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Metallic'].default_value = metal
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = spec
    if coat:
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Coat Roughness'].default_value = coat_rough
    if aniso:
        p.inputs['Anisotropic'].default_value = aniso
    if emission is not None:
        p.inputs['Emission Color'].default_value = (*emission, 1)
        p.inputs['Emission Strength'].default_value = strength
    return p


def noise_rough(N, L, p, rough, var, scale, stretch=(1, 1, 1), bump=0.0, bump_dist=0.002, coord='Object'):
    tc = N.new('ShaderNodeTexCoord')
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = stretch
    L.new(tc.outputs[coord], mp.inputs['Vector'])
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = scale
    nz.inputs['Detail'].default_value = 5.0
    nz.inputs['Roughness'].default_value = 0.6
    L.new(mp.outputs['Vector'], nz.inputs['Vector'])
    if var:
        mr = N.new('ShaderNodeMapRange')
        mr.inputs['From Min'].default_value = 0.3
        mr.inputs['From Max'].default_value = 0.7
        mr.inputs['To Min'].default_value = max(0.02, rough - var)
        mr.inputs['To Max'].default_value = rough + var
        L.new(nz.outputs['Fac'], mr.inputs['Value'])
        L.new(mr.outputs['Result'], p.inputs['Roughness'])
    if bump:
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = bump
        bp.inputs['Distance'].default_value = bump_dist
        L.new(nz.outputs['Fac'], bp.inputs['Height'])
        L.new(bp.outputs['Normal'], p.inputs['Normal'])
    return nz


def mat_pbr(name, color, metal=0.0, rough=0.5, spec=0.5, coat=0.0, coat_rough=0.08, rough_var=0.0,
            noise_scale=30.0, stretch=(1, 1, 1), bump=0.0, bump_dist=0.002, emission=None, strength=0.0,
            fade=False, aniso=0.0):
    """Principled material. fade=True adds a CTRL_alpha value (1 = opaque) the handler animates."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = principled(N, color, metal, rough, spec, coat, coat_rough, emission, strength, aniso)
    if rough_var or bump:
        noise_rough(N, L, p, rough, rough_var, noise_scale, stretch, bump, bump_dist)
    sh = p.outputs['BSDF']
    if fade:
        a = ctrl(nt, 'CTRL_alpha', 1.0)
        tr = N.new('ShaderNodeBsdfTransparent')
        mix = N.new('ShaderNodeMixShader')
        L.new(a, mix.inputs['Fac'])
        L.new(tr.outputs[0], mix.inputs[1])
        L.new(sh, mix.inputs[2])
        sh = mix.outputs[0]
    L.new(sh, out.inputs['Surface'])
    return m


def mat_emit(name, color, strength, fade_edges=0.0, alpha=1.0):
    """Emission with a CTRL_level multiplier (0 = off, fully transparent).

    fade_edges > 0 fades the surface at grazing angles (layer-weight blend), so a tube or an
    ellipsoid reads as a soft glow instead of a solid object."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = ctrl(nt, 'CTRL_level', 1.0)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(mnode(N, L, 'MULTIPLY', lvl, strength), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    fac = mnode(N, L, 'MULTIPLY', lvl, alpha, clamp_=True)
    if fade_edges:
        lw = N.new('ShaderNodeLayerWeight')
        lw.inputs['Blend'].default_value = fade_edges
        facing = mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])
        facing = mnode(N, L, 'POWER', facing, 1.6)
        fac = mnode(N, L, 'MULTIPLY', fac, facing)
    L.new(fac, mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def mat_glass(name, tint=(0.9, 0.95, 0.97), alpha=0.06, gloss=0.07, rough=0.05):
    """Clear panel without stochastic alpha: transparent (deterministic alpha) + a weak glossy."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    gl = N.new('ShaderNodeBsdfGlossy')
    gl.inputs['Color'].default_value = (gloss, gloss, gloss, 1)
    gl.inputs['Roughness'].default_value = rough
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = tuple(c * (1 - alpha) for c in tint) + (1,)
    add = N.new('ShaderNodeAddShader')
    L.new(tr.outputs[0], add.inputs[0])
    L.new(gl.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return m


# ------------------------------------------------------------------ primitives
def _mesh_object(name, bm, mat, coll):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


def box(name, size, loc, mat, coll, bevel=0.0, segs=2):
    """Axis-aligned box: size (x, y, z), centre loc. A bevel modifier rounds the edges."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    ob = _mesh_object(name, bm, mat, coll)
    ob.location = loc
    if bevel:
        b = ob.modifiers.new('bevel', 'BEVEL')
        b.width = bevel
        b.segments = segs
        b.limit_method = 'ANGLE'
        b.harden_normals = False
        for p in ob.data.polygons:
            p.use_smooth = True
        ob.data.set_sharp_from_angle(angle=math.radians(40))
    return ob


def box_minmax(name, lo, hi, mat, coll, bevel=0.0, segs=2):
    lo, hi = Vector(lo), Vector(hi)
    return box(name, tuple(hi - lo), tuple((hi + lo) / 2), mat, coll, bevel, segs)


def cyl(name, r, depth, loc, axis, mat, coll, verts=32, smooth_=True, r2=None):
    """Cylinder (or cone when r2 is given) along 'X', 'Y' or 'Z', centred at loc."""
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r,
                          radius2=r if r2 is None else r2, depth=depth)
    rot = {'X': (0, math.pi / 2, 0), 'Y': (math.pi / 2, 0, 0), 'Z': (0, 0, 0)}[axis]
    from mathutils import Euler
    M = Euler(rot).to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    ob = _mesh_object(name, bm, mat, coll)
    ob.location = loc
    if smooth_:
        for p in ob.data.polygons:
            p.use_smooth = True
        ob.data.set_sharp_from_angle(angle=math.radians(50))
    return ob


def torus(name, R, r, loc, axis, mat, coll, major=40, minor=12):
    bm = bmesh.new()
    verts = []
    for i in range(major):
        a = 2 * math.pi * i / major
        ring = []
        for j in range(minor):
            b = 2 * math.pi * j / minor
            x = (R + r * math.cos(b)) * math.cos(a)
            y = (R + r * math.cos(b)) * math.sin(a)
            z = r * math.sin(b)
            ring.append(bm.verts.new((x, y, z)))
        verts.append(ring)
    for i in range(major):
        for j in range(minor):
            a, b = verts[i][j], verts[(i + 1) % major][j]
            c, d = verts[(i + 1) % major][(j + 1) % minor], verts[i][(j + 1) % minor]
            bm.faces.new((a, b, c, d))
    from mathutils import Euler
    rot = {'X': (0, math.pi / 2, 0), 'Y': (math.pi / 2, 0, 0), 'Z': (0, 0, 0)}[axis]
    bmesh.ops.transform(bm, matrix=Euler(rot).to_matrix().to_4x4(), verts=bm.verts)
    ob = _mesh_object(name, bm, mat, coll)
    ob.location = loc
    for p in ob.data.polygons:
        p.use_smooth = True
    return ob


def flange(name, r, thick, loc, axis, mat, coll, bolts=8, bolt_mat=None):
    """Round vacuum flange: a disc plus a ring of bolt heads."""
    obs = [cyl(name, r, thick, loc, axis, mat, coll, verts=40)]
    if bolts and bolt_mat is not None:
        for k in range(bolts):
            a = 2 * math.pi * (k + 0.5) / bolts
            u, v = math.cos(a) * r * 0.8, math.sin(a) * r * 0.8
            off = {'X': (thick / 2 + 0.004, u, v), 'Y': (u, -(thick / 2 + 0.004), v), 'Z': (u, v, thick / 2 + 0.004)}[axis]
            if axis == 'Y':
                off = (u, -(thick / 2 + 0.004), v)
            p = Vector(loc) + Vector(off)
            obs.append(cyl('%s_bolt%d' % (name, k), r * 0.07, 0.012, tuple(p), axis, bolt_mat, coll, verts=8))
    return obs


def join(obs, name=None):
    """Join mesh objects into the first one (keeps modifiers of the first only)."""
    obs = [o for o in obs if o is not None]
    if len(obs) == 1:
        return obs[0]
    with bpy.context.temp_override(active_object=obs[0], selected_editable_objects=obs, object=obs[0]):
        bpy.ops.object.join()
    if name:
        obs[0].name = name
    return obs[0]


def apply_mods(ob):
    with bpy.context.temp_override(active_object=ob, object=ob, selected_editable_objects=[ob]):
        for m in list(ob.modifiers):
            bpy.ops.object.modifier_apply(modifier=m.name)


# ------------------------------------------------------------------ lights
def area_light(name, loc, target, size, size_y, power, color, coll, spread=180.0, shape='RECTANGLE',
               glossy=True, diffuse=True, shadow=True):
    d = bpy.data.lights.new(name, 'AREA')
    d.shape = shape
    d.size = size
    d.size_y = size_y
    d.energy = power
    d.color = color
    d.spread = math.radians(spread)
    d.use_shadow = shadow
    ob = bpy.data.objects.new(name, d)
    coll.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False
    ob.visible_glossy = glossy
    ob.visible_diffuse = diffuse
    return ob


def point_light(name, loc, power, color, coll, radius=0.05):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy = power
    d.color = color
    d.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, d)
    coll.objects.link(ob)
    ob.location = loc
    ob.visible_camera = False
    return ob
