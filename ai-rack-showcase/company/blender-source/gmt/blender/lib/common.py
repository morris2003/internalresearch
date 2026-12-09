"""Shared helpers for the GMT hero sequence: easing, materials, lights, camera, particles.

Copied from the approved membrane lib/common.py (easing, hash01, materials, studio rig, contact
shadow, point cloud, sweep tubes, camera keys) plus the lincotech common.py helpers (mat_pbr,
noise_rough, box, box_minmax, cyl, torus, mat_emit with fade_edges) and new mask helpers.
Everything here is deterministic: no global RNG state, no time-dependent seeds.
"""
import math

import bpy
import bmesh
from mathutils import Matrix, Vector

ACCENT_CYAN = (0.27, 0.80, 0.85)      # linear-ish #8ce6ed
ACCENT_VIOLET = (0.58, 0.47, 1.00)    # linear-ish #c9b7ff
WARM = (1.0, 0.965, 0.93)

# flow colours (linear). Saturated enough to read on the light page (#f3f5f9) too.
C_FEED = (0.30, 0.16, 1.00)        # violet: feed / retained particles
C_RETENTATE = (0.16, 0.05, 0.62)   # deep violet
C_PERMEATE = (0.10, 0.62, 1.00)    # light blue / cyan-blue: permeate, water
C_WATER = (0.05, 0.78, 0.82)       # cyan: non-solvent water (stage 3)
C_SOLVENT = (0.06, 0.20, 1.00)     # blue: solvent / bore fluid
C_DOPE = (0.95, 0.62, 0.22)        # pale amber dope (base colour)


# ---------------------------------------------------------------- easing
def clamp01(t):
    return max(0.0, min(1.0, t))


def smootherstep(t):
    t = clamp01(t)
    return t * t * t * (t * (t * 6 - 15) + 10)


def smoothstep(t):
    t = clamp01(t)
    return t * t * (3 - 2 * t)


def ramp(f, a, b):
    """Eased 0..1 between a and b (frames or local times)."""
    if b <= a:
        return 1.0 if f >= b else 0.0
    return smootherstep((f - a) / (b - a))


def lin(f, a, b):
    if b <= a:
        return 1.0 if f >= b else 0.0
    return clamp01((f - a) / (b - a))


def lerp(a, b, t):
    return a + (b - a) * t


def lerpv(a, b, t):
    return tuple(x + (y - x) * t for x, y in zip(a, b))


def keyed(f, keys, log=False):
    """Piecewise eased interpolation of a scalar or tuple through [(frame, value), ...]."""
    if f <= keys[0][0]:
        return keys[0][1]
    for (fa, va), (fb, vb) in zip(keys, keys[1:]):
        if f <= fb:
            t = ramp(f, fa, fb)
            if isinstance(va, (tuple, list)):
                return lerpv(va, vb, t)
            if log:
                return math.exp(lerp(math.log(va), math.log(vb), t))
            return lerp(va, vb, t)
    return keys[-1][1]


def hash01(*ints):
    """Deterministic pseudo-random 0..1 from integers (no RNG state)."""
    h = 2166136261
    for i in ints:
        h = ((h ^ (int(i) & 0xffffffff)) * 16777619) & 0xffffffff
        h ^= h >> 13
        h = (h * 0x5bd1e995) & 0xffffffff
        h ^= h >> 15
    return (h & 0xffffff) / float(0x1000000)


# ---------------------------------------------------------------- scene objects
def link(ob, coll):
    coll.objects.link(ob)
    return ob


def new_empty(name, coll, parent=None):
    e = bpy.data.objects.new(name, None)
    coll.objects.link(e)
    e.empty_display_size = 0.3
    if parent is not None:
        e.parent = parent
    return e


def mesh_object(name, bm_or_me, coll, mat=None, smooth=True, sharp_angle=None):
    if isinstance(bm_or_me, bmesh.types.BMesh):
        me = bpy.data.meshes.new(name)
        bm_or_me.to_mesh(me)
        bm_or_me.free()
    else:
        me = bm_or_me
    if smooth:
        for p in me.polygons:
            p.use_smooth = True
    if sharp_angle is not None:
        me.set_sharp_from_angle(angle=math.radians(sharp_angle))
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


def lathe(name, profile, coll, mat=None, seg=96, axis='Z', a0=0.0, a1=2 * math.pi, cap=False, smooth=True,
          closed=False, sharp=40):
    """closed=True: the profile is a closed polygon (a solid section); sector cut faces are capped."""
    """Revolve a (r, h) profile around an axis. Open profiles stay open unless cap=True."""
    bm = bmesh.new()
    full = abs((a1 - a0) - 2 * math.pi) < 1e-6
    n = seg if full else seg + 1
    rings = []
    for (r, h) in profile:
        ring = []
        for i in range(n):
            a = a0 + (a1 - a0) * i / seg
            c, s = r * math.cos(a), r * math.sin(a)
            if axis == 'Z':
                co = (c, s, h)
            elif axis == 'X':
                co = (h, c, s)
            else:
                co = (c, h, s)
            ring.append(bm.verts.new(co))
        rings.append(ring)
    pairs = list(zip(rings, rings[1:]))
    if closed:
        pairs.append((rings[-1], rings[0]))
    for A, B in pairs:
        for i in range(seg):
            j = (i + 1) % n
            try:
                bm.faces.new((A[i], A[j], B[j], B[i]))
            except ValueError:
                pass
    if closed and not full:
        for idx in (0, n - 1):
            try:
                bm.faces.new([ring[idx] for ring in rings])
            except ValueError:
                pass
    if cap:
        for ring in (rings[0], rings[-1]):
            if profile[rings.index(ring)][0] > 1e-6:
                try:
                    bm.faces.new(ring)
                except ValueError:
                    pass
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return mesh_object(name, bm, coll, mat, smooth=smooth, sharp_angle=sharp)


def tube_mesh(name, r_out, r_in, length, coll, mat=None, seg=64, a0=0.0, a1=2 * math.pi, axis='X',
              mat_inner=None):
    """Hollow cylinder along an axis, optionally only an angular sector (closed solid)."""
    bm = bmesh.new()
    full = abs((a1 - a0) - 2 * math.pi) < 1e-6
    n = seg if full else seg + 1
    rows = {}
    for key, r in (('o', r_out), ('i', r_in)):
        for end, x in ((0, -length / 2), (1, length / 2)):
            row = []
            for k in range(n):
                a = a0 + (a1 - a0) * k / seg
                c, s = r * math.cos(a), r * math.sin(a)
                co = (x, c, s) if axis == 'X' else (c, s, x)
                row.append(bm.verts.new(co))
            rows[key, end] = row
    o0, o1, i0, i1 = rows['o', 0], rows['o', 1], rows['i', 0], rows['i', 1]
    inner_faces = []
    for k in range(seg):
        k2 = (k + 1) % n
        bm.faces.new((o0[k], o0[k2], o1[k2], o1[k]))
        inner_faces.append(bm.faces.new((i0[k2], i0[k], i1[k], i1[k2])))
        bm.faces.new((o0[k2], o0[k], i0[k], i0[k2]))
        bm.faces.new((o1[k], o1[k2], i1[k2], i1[k]))
    if not full:
        bm.faces.new((o0[0], i0[0], i1[0], o1[0]))
        bm.faces.new((i0[-1], o0[-1], o1[-1], i1[-1]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    if mat_inner is not None:
        for f in inner_faces:
            f.material_index = 1
    ob = mesh_object(name, bm, coll, mat, smooth=True, sharp_angle=50)
    if mat_inner is not None:
        ob.data.materials.append(mat_inner)
    return ob


# ---------------------------------------------------------------- materials
def _nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return nt, nt.nodes, nt.links


def control_value(nt, name, value):
    n = nt.nodes.new('ShaderNodeValue')
    n.name = n.label = name
    n.outputs[0].default_value = value
    return n


def set_ctrl(mat, name, value):
    mat.node_tree.nodes[name].outputs[0].default_value = value


def add_fade(mat, value=1.0):
    """Wrap a material's surface output in a mix with a Transparent BSDF driven by CTRL_alpha.

    CTRL_alpha = 1 fully visible, 0 gone. Used so nothing ever pops in or out.
    """
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    a = control_value(nt, 'CTRL_alpha', value)
    L.new(a.outputs[0], mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(src, mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def mat_glass(name, tint=(0.95, 0.97, 0.98), rough=0.04, ior=1.5, shadow=0.86, coat=0.0):
    """Clear polymer / liquid: refraction for camera rays, mostly transparent to shadow rays."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*tint, 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['IOR'].default_value = ior
    p.inputs['Transmission Weight'].default_value = 1.0
    if coat:
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Coat Roughness'].default_value = 0.03
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (shadow, shadow, shadow, 1)
    lp = N.new('ShaderNodeLightPath')
    mix = N.new('ShaderNodeMixShader')
    L.new(lp.outputs['Is Shadow Ray'], mix.inputs['Fac'])
    L.new(p.outputs['BSDF'], mix.inputs[1])
    L.new(tr.outputs['BSDF'], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def mat_solid(name, color, rough=0.5, coat=0.0, sheen=0.0, translucent=0.0, spec=0.5, bump=0.0,
              metal=0.0, aniso=0.0, sss=0.0, emit=None, emit_strength=0.0):
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    if bump:
        tc = N.new('ShaderNodeTexCoord')
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = 9.0
        nz.inputs['Detail'].default_value = 4.0
        L.new(tc.outputs['Object'], nz.inputs['Vector'])
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = bump
        bp.inputs['Distance'].default_value = 0.02
        L.new(nz.outputs['Fac'], bp.inputs['Height'])
        L.new(bp.outputs['Normal'], p.inputs['Normal'])
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = spec
    p.inputs['Metallic'].default_value = metal
    if aniso:
        p.inputs['Anisotropic'].default_value = aniso
    if sss:
        p.inputs['Subsurface Weight'].default_value = sss
        p.inputs['Subsurface Radius'].default_value = (0.05, 0.05, 0.05)
        p.inputs['Subsurface Scale'].default_value = 0.05
    if coat:
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Coat Roughness'].default_value = 0.08
    if sheen:
        p.inputs['Sheen Weight'].default_value = sheen
        p.inputs['Sheen Roughness'].default_value = 0.5
    if emit:
        p.inputs['Emission Color'].default_value = (*emit, 1)
        p.inputs['Emission Strength'].default_value = emit_strength
    if translucent:
        t = N.new('ShaderNodeBsdfTranslucent')
        t.inputs['Color'].default_value = (*color, 1)
        m = N.new('ShaderNodeMixShader')
        m.inputs['Fac'].default_value = translucent
        L.new(p.outputs['BSDF'], m.inputs[1])
        L.new(t.outputs['BSDF'], m.inputs[2])
        L.new(m.outputs[0], out.inputs['Surface'])
    else:
        L.new(p.outputs['BSDF'], out.inputs['Surface'])
    return mat


def mat_steel(name, tint=(0.80, 0.81, 0.82), rough=0.22, aniso=0.6):
    """Brushed stainless: metallic, anisotropic along the object's U."""
    return mat_solid(name, tint, rough=rough, metal=1.0, aniso=aniso, spec=0.5)


def mat_particle(name, color, strength=2.5, core=0.6):
    """Self-lit particle: emissive core with a darker, coloured rim so it reads on light pages."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Roughness'].default_value = 0.25
    p.inputs['Coat Weight'].default_value = 0.4
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.45
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*[min(1.0, c * 0.85 + 0.15 * core) for c in color], 1)
    st = N.new('ShaderNodeMath')
    st.operation = 'MULTIPLY'
    inv = N.new('ShaderNodeMath')
    inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.0
    L.new(lw.outputs['Facing'], inv.inputs[1])
    L.new(inv.outputs[0], st.inputs[0])
    sv = control_value(nt, 'CTRL_emit', strength)
    L.new(sv.outputs[0], st.inputs[1])
    L.new(st.outputs[0], em.inputs['Strength'])
    add = N.new('ShaderNodeAddShader')
    L.new(p.outputs[0], add.inputs[0])
    L.new(em.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return mat


def mat_emit_simple(name, color, strength=3.0):
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    sv = control_value(nt, 'CTRL_emit', strength)
    L.new(sv.outputs[0], em.inputs['Strength'])
    L.new(em.outputs[0], out.inputs['Surface'])
    return mat


def set_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


# ---------------------------------------------------------------- lights / camera
def area_light(name, coll, loc, target, size, size_y, power, color, spread=180.0, shape='RECTANGLE',
               glossy=True, diffuse=True):
    d = bpy.data.lights.new(name, 'AREA')
    d.shape = shape
    d.size = size
    d.size_y = size_y
    d.energy = power
    d.color = color
    d.spread = math.radians(spread)
    ob = bpy.data.objects.new(name, d)
    coll.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False
    ob.visible_glossy = glossy
    ob.visible_diffuse = diffuse
    return ob


def studio_rig(coll, center=(0, 0, 0), scale=1.0, k=1.0, rims=True, prefix='', rot_z=0.0, rim_k=1.0, back_k=1.0):
    """Soft key upper front-left, top strip, low fill, cyan rim left-back, violet rim right-back.

    Positions scale with `scale` (subject size ~ 2*scale units); powers scale with scale^2.
    """
    c = Vector(center)
    s = scale
    p2 = s * s * k
    L = {}
    L['key'] = area_light(prefix + 'Key', coll, c + Vector((-2.6, -4.2, 4.6)) * s, c, 5.0 * s, 3.0 * s, 1450 * p2, WARM, spread=120)
    L['top'] = area_light(prefix + 'Top', coll, c + Vector((0.0, -1.4, 4.4)) * s, c, 8.0 * s, 0.8 * s, 420 * p2, (1, 0.99, 0.98), spread=90)
    L['fill'] = area_light(prefix + 'Fill', coll, c + Vector((2.5, -6.5, -0.4)) * s, c, 6.0 * s, 2.5 * s, 240 * p2, (0.92, 0.96, 1.0), spread=150)
    if rims:
        L['cyan'] = area_light(prefix + 'RimCyan', coll, c + Vector((-6.0, 4.2, 1.6)) * s, c, 1.2 * s, 5.0 * s, 620 * p2 * rim_k, ACCENT_CYAN, spread=60)
        L['violet'] = area_light(prefix + 'RimViolet', coll, c + Vector((6.0, 4.2, 1.8)) * s, c, 1.2 * s, 5.0 * s, 620 * p2 * rim_k, ACCENT_VIOLET, spread=60)
        L['back'] = area_light(prefix + 'Back', coll, c + Vector((0.0, 5.5, 4.6)) * s, c, 9.0 * s, 1.2 * s, 300 * p2 * back_k, (0.96, 0.98, 1.0), spread=90)
    if rot_z:
        # rotate the whole rig about a vertical axis through the centre (camera no longer at -Y)
        R = Matrix.Translation(c) @ Matrix.Rotation(math.radians(rot_z), 4, 'Z') @ Matrix.Translation(-c)
        for ob in L.values():
            m0 = Matrix.LocRotScale(ob.location, ob.rotation_euler.to_quaternion(), Vector((1, 1, 1)))
            ob.matrix_world = R @ m0
    return L


def new_camera(name, coll, lens=50.0):
    cd = bpy.data.cameras.new(name)
    cd.sensor_fit = 'HORIZONTAL'
    cd.sensor_width = 36.0
    cd.clip_start = 0.01
    cd.clip_end = 500
    cd.lens = lens
    cam = bpy.data.objects.new(name, cd)
    coll.objects.link(cam)
    cam.rotation_mode = 'QUATERNION'
    return cam


def orbit(tgt, az, el, dist):
    """Camera location/rotation looking at tgt. az 0 = from -Y (front), +az swings toward +X."""
    az_r, el_r = math.radians(az), math.radians(el)
    d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
    loc = Vector(tgt) + d * dist
    rot = (-d).to_track_quat('-Z', 'Y')
    return loc, rot


def place_camera(cam, tgt, az, el, dist, lens=None, roll=0.0):
    loc, rot = orbit(tgt, az, el, dist)
    if roll:
        rot = rot @ Matrix.Rotation(math.radians(roll), 4, 'Z').to_quaternion()
    cam.location = loc
    cam.rotation_quaternion = rot
    if lens is not None:
        cam.data.lens = lens


def shadow_floor(coll, z, size=60.0, name='Floor'):
    """Shadow catcher plane (transparent film keeps only the shadow)."""
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, z))
    fl = bpy.context.active_object
    for c in fl.users_collection:
        c.objects.unlink(fl)
    coll.objects.link(fl)
    fl.name = name
    fl.is_shadow_catcher = True
    fl.visible_glossy = False
    fl.visible_diffuse = False
    fl.visible_transmission = False
    fl.visible_volume_scatter = False
    fm = bpy.data.materials.new(name + 'Mat')
    nt, N, L = _nodes(fm)
    fd = N.new('ShaderNodeBsdfDiffuse')
    fd.inputs['Color'].default_value = (0.5, 0.5, 0.5, 1)
    L.new(fd.outputs[0], N.new('ShaderNodeOutputMaterial').inputs['Surface'])
    fl.data.materials.append(fm)
    return fl


# ---------------------------------------------------------------- instanced particles
def point_cloud(name, coll, proto, mat=None, n=1):
    """Object whose mesh vertices are instanced with `proto`; per-point radius via attribute 'r'.

    Call set_points(ob, pts, radii) every frame. Geometry nodes realise the instances.
    """
    me = bpy.data.meshes.new(name)
    me.from_pydata([(0, 0, 0)] * n, [], [])
    # the material also in the object's slot (the render takes it from Set Material below): the real-time light bake
    # (tools/rt_light.py) tells lit objects by their slots, and a lit instancer is a mover that casts nothing into the
    # bake (unlit, its instances froze their shadows and emission into the lightmap at the bake frame)
    if mat is not None:
        me.materials.append(mat)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    gn = ob.modifiers.new('inst', 'NODES')
    ng = bpy.data.node_groups.new(name + '_gn', 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N, L = ng.nodes, ng.links
    gi, go = N.new('NodeGroupInput'), N.new('NodeGroupOutput')
    inst = N.new('GeometryNodeInstanceOnPoints')
    oi = N.new('GeometryNodeObjectInfo')
    oi.inputs['Object'].default_value = proto
    oi.transform_space = 'ORIGINAL'
    ra = N.new('GeometryNodeInputNamedAttribute')
    ra.data_type = 'FLOAT'
    ra.inputs['Name'].default_value = 'r'
    rot = N.new('GeometryNodeInputNamedAttribute')
    rot.data_type = 'FLOAT_VECTOR'
    rot.inputs['Name'].default_value = 'rot'
    sx = N.new('GeometryNodeInputNamedAttribute')
    sx.data_type = 'FLOAT_VECTOR'
    sx.inputs['Name'].default_value = 'scl'
    mul = N.new('ShaderNodeVectorMath')
    mul.operation = 'SCALE'
    L.new(sx.outputs['Attribute'], mul.inputs[0])
    L.new(ra.outputs['Attribute'], mul.inputs['Scale'])
    real = N.new('GeometryNodeRealizeInstances')
    L.new(gi.outputs[0], inst.inputs['Points'])
    L.new(oi.outputs['Geometry'], inst.inputs['Instance'])
    L.new(mul.outputs[0], inst.inputs['Scale'])
    L.new(rot.outputs['Attribute'], inst.inputs['Rotation'])
    L.new(inst.outputs[0], real.inputs[0])
    sm = N.new('GeometryNodeSetMaterial')
    if mat is not None:
        sm.inputs['Material'].default_value = mat
    L.new(real.outputs[0], sm.inputs[0])
    L.new(sm.outputs[0], go.inputs[0])
    gn.node_group = ng
    return ob


def set_points(ob, pts, radii, rots=None, scales=None):
    """Replace the point cloud: pts [(x,y,z)], radii [r] (0 hides a point), optional euler rots / xyz scales."""
    me = ob.data
    n = len(pts)
    if n == 0:
        pts, radii = [(0, 0, -1e4)], [0.0]
        n = 1
    me.clear_geometry()
    me.vertices.add(n)
    flat = [c for p in pts for c in p]
    me.vertices.foreach_set('co', flat)
    for nm, typ in (('r', 'FLOAT'), ('rot', 'FLOAT_VECTOR'), ('scl', 'FLOAT_VECTOR')):
        if nm in me.attributes:
            me.attributes.remove(me.attributes[nm])
    a = me.attributes.new('r', 'FLOAT', 'POINT')
    a.data.foreach_set('value', list(radii))
    ro = me.attributes.new('rot', 'FLOAT_VECTOR', 'POINT')
    ro.data.foreach_set('vector', [c for r in (rots or [(0, 0, 0)] * n) for c in r])
    sc = me.attributes.new('scl', 'FLOAT_VECTOR', 'POINT')
    sc.data.foreach_set('vector', [c for s in (scales or [(1, 1, 1)] * n) for c in s])
    me.update()


def proto_sphere(name, coll, mat=None, subdiv=3):
    """Unit-radius smooth sphere used as an instance prototype (hidden from render)."""
    bm = bmesh.new()
    bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    ob = mesh_object(name, bm, coll, mat, smooth=True)
    ob.hide_render = True
    ob.hide_viewport = True
    return ob


def proto_capsule(name, coll, mat=None, seg=16):
    """Unit streak: radius 1, long axis X from -1..+1 with rounded ends (scaled per point)."""
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=seg, v_segments=seg // 2 + 2, radius=1.0)
    ob = mesh_object(name, bm, coll, mat, smooth=True)
    ob.hide_render = True
    ob.hide_viewport = True
    return ob


# ---------------------------------------------------------------- framing
def fit_view(scene, cam, pts, tgt, az, el, lens, margin=0.1, iters=14):
    """Solve target and distance so world points `pts` fill [margin, 1-margin] of the frame."""
    from bpy_extras.object_utils import world_to_camera_view
    tgt = Vector(tgt)
    dist = 15.0
    cam.data.lens = lens
    aspect = scene.render.resolution_y / scene.render.resolution_x
    for _ in range(iters):
        loc, rot = orbit(tgt, az, el, dist)
        cam.location = loc
        cam.rotation_quaternion = rot
        bpy.context.view_layer.update()
        xs, ys = [], []
        for p in pts:
            v = world_to_camera_view(scene, cam, Vector(p))
            xs.append(v.x)
            ys.append(v.y)
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        w = dist * cam.data.sensor_width / lens
        right = rot @ Vector((1, 0, 0))
        up = rot @ Vector((0, 1, 0))
        tgt = tgt + right * ((x0 + x1) / 2 - 0.5) * w + up * ((y0 + y1) / 2 - 0.5) * w * aspect
        s = max((x1 - x0) / (1 - 2 * margin), (y1 - y0) / (1 - 2 * margin))
        dist *= s ** 0.85
    return tuple(tgt), dist


def bbox_points(objs):
    pts = []
    for ob in objs:
        mw = ob.matrix_world
        for c in ob.bound_box:
            pts.append(mw @ Vector(c))
    return pts


def cam_keys_apply(cam, f, keys):
    """keys: [(frame, (tgt, az, el, dist, lens))]; eased between keys, distance interpolated in log."""
    if f <= keys[0][0]:
        st = keys[0][1]
    elif f >= keys[-1][0]:
        st = keys[-1][1]
    else:
        for (fa, a), (fb, b) in zip(keys, keys[1:]):
            if fa <= f <= fb:
                t = ramp(f, fa, fb)
                st = (lerpv(a[0], b[0], t), lerp(a[1], b[1], t), lerp(a[2], b[2], t),
                      math.exp(lerp(math.log(a[3]), math.log(b[3]), t)), lerp(a[4], b[4], t))
                break
    tgt, az, el, dist, lens = st
    place_camera(cam, tgt, az, el, dist, lens)
    return st


def mono_cubic(xs, ys, x):
    """Monotone cubic Hermite (Fritsch-Carlson) through (xs, ys) evaluated at x; zero slope at both ends and
    at local extrema / flat segments, so a path through keys never overshoots and never stops at an inner key
    that lies on a monotone run (REVIEW2 item 2: no camera stops mid-shot)."""
    n = len(xs)
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    d = [(ys[i + 1] - ys[i]) / (xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [0.0] * n
    for i in range(1, n - 1):
        if d[i - 1] * d[i] <= 0:
            m[i] = 0.0
        else:
            w1 = 2 * (xs[i + 1] - xs[i]) + (xs[i] - xs[i - 1])
            w2 = (xs[i + 1] - xs[i]) + 2 * (xs[i] - xs[i - 1])
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    for i in range(n - 1):
        if xs[i] <= x <= xs[i + 1]:
            h = xs[i + 1] - xs[i]
            t = (x - xs[i]) / h
            h00 = 2 * t ** 3 - 3 * t ** 2 + 1
            h10 = t ** 3 - 2 * t ** 2 + t
            h01 = -2 * t ** 3 + 3 * t ** 2
            h11 = t ** 3 - t ** 2
            return h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1]
    return ys[-1]


def cam_spline_apply(cam, f, keys):
    """keys: [(frame, (tgt, az, el, dist, lens))]; one continuous move through all keys (monotone cubic per
    component, distance in log), zero velocity only at the first / last key and where a component turns."""
    fs = [k[0] for k in keys]
    comp = []
    for j in range(3):
        comp.append(mono_cubic(fs, [k[1][0][j] for k in keys], f))
    az = mono_cubic(fs, [k[1][1] for k in keys], f)
    el = mono_cubic(fs, [k[1][2] for k in keys], f)
    dist = math.exp(mono_cubic(fs, [math.log(k[1][3]) for k in keys], f))
    lens = mono_cubic(fs, [k[1][4] for k in keys], f)
    place_camera(cam, tuple(comp), az, el, dist, lens)
    return tuple(comp), az, el, dist, lens


def streak_rot(d):
    """Euler rotation that points the capsule's local X along direction d."""
    d = Vector(d)
    if d.length < 1e-9:
        return (0.0, 0.0, 0.0)
    return tuple(d.normalized().to_track_quat('X', 'Z').to_euler())


class Shot:
    """Base for a shot: collection, camera, apply(f)."""
    exposure = 0.0
    transparent_glass = True

    def __init__(self, coll):
        self.coll = coll
        self.cam = None

    def apply(self, f):
        raise NotImplementedError


def catmull(pts, n_per=12):
    """Smooth polyline through control points (Catmull-Rom), returns list of Vectors."""
    P = [Vector(p) for p in pts]
    P = [P[0] + (P[0] - P[1])] + P + [P[-1] + (P[-1] - P[-2])]
    out = []
    for i in range(1, len(P) - 2):
        p0, p1, p2, p3 = P[i - 1], P[i], P[i + 1], P[i + 2]
        for k in range(n_per):
            t = k / n_per
            t2, t3 = t * t, t * t * t
            out.append(0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 + (-p0 + 3 * p1 - 3 * p2 + p3) * t3))
    out.append(P[-2])
    return out


def sweep_tube(name, coll, pts, radius, mat=None, seg=16, n_per=12):
    """Round tube along a smooth path; UV.x = normalised arc length (0 at first point), UV.y = around."""
    path = catmull(pts, n_per)
    lens = [0.0]
    for a, b in zip(path, path[1:]):
        lens.append(lens[-1] + (b - a).length)
    total = lens[-1]
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    rings = []
    prev_n = None
    for i, p in enumerate(path):
        t = (path[min(i + 1, len(path) - 1)] - path[max(i - 1, 0)]).normalized()
        if prev_n is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
            nrm = (ref - t * ref.dot(t)).normalized()
        else:
            nrm = (prev_n - t * prev_n.dot(t)).normalized()
        prev_n = nrm
        bi = t.cross(nrm)
        ring = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            ring.append(bm.verts.new(p + (nrm * math.cos(a) + bi * math.sin(a)) * radius))
        rings.append(ring)
    for i in range(len(rings) - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
            for loop, (ii, kk) in zip(f.loops, ((i, k), (i, k + 1), (i + 1, k + 1), (i + 1, k))):
                loop[uv].uv = (lens[ii] / total, kk / seg)
    ob = mesh_object(name, bm, coll, mat, smooth=True)
    return ob, total


def mat_flow_tube(name, color, strength=2.5, pulses=6.0, fade_start=True, fade_end=False, glass=False):
    """Coloured liquid in a tube: base colour + emissive pulses moving toward +u (CTRL_t),
    overall CTRL_alpha, soft fade over the first / last 35 % of u so open ends never show."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*[c * 0.55 for c in color], 1)
    p.inputs['Roughness'].default_value = 0.12
    p.inputs['Coat Weight'].default_value = 1.0
    p.inputs['Coat Roughness'].default_value = 0.05
    uvn = N.new('ShaderNodeUVMap')
    sp = N.new('ShaderNodeSeparateXYZ')
    L.new(uvn.outputs[0], sp.inputs[0])
    t = control_value(nt, 'CTRL_t', 0.0)

    def m(op, a, b=None):
        n = N.new('ShaderNodeMath')
        n.operation = op
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]
    fr = m('FRACT', m('SUBTRACT', m('MULTIPLY', sp.outputs['X'], pulses), t.outputs[0]))
    band = N.new('ShaderNodeMapRange')
    band.interpolation_type = 'SMOOTHSTEP'
    band.inputs['From Min'].default_value = 0.45
    band.inputs['From Max'].default_value = 1.0
    L.new(fr, band.inputs['Value'])
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(m('MULTIPLY', m('ADD', m('MULTIPLY', band.outputs['Result'], 1.0), 0.15), strength), em.inputs['Strength'])
    add = N.new('ShaderNodeAddShader')
    L.new(p.outputs[0], add.inputs[0])
    L.new(em.outputs[0], add.inputs[1])
    # alpha: CTRL_alpha * end fades
    a = control_value(nt, 'CTRL_alpha', 1.0)
    alpha = a.outputs[0]
    if fade_start:
        f0 = N.new('ShaderNodeMapRange'); f0.interpolation_type = 'SMOOTHSTEP'
        f0.inputs['From Min'].default_value = 0.0; f0.inputs['From Max'].default_value = 0.45
        L.new(sp.outputs['X'], f0.inputs['Value'])
        alpha = m('MULTIPLY', alpha, f0.outputs[0])
    if fade_end:
        f1 = N.new('ShaderNodeMapRange'); f1.interpolation_type = 'SMOOTHSTEP'
        f1.inputs['From Min'].default_value = 1.0; f1.inputs['From Max'].default_value = 0.55
        L.new(sp.outputs['X'], f1.inputs['Value'])
        alpha = m('MULTIPLY', alpha, f1.outputs[0])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(alpha, mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(add.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def contact_shadow(coll, floor, center, height=3.6, spot_w=2600.0, lift_w=3500.0, cone=78.0, soft=1.5, scale=1.0):
    """Make the shadow catcher see only a soft overhead spot (the contact shadow) and an unshadowed
    lift light (sets how dark that shadow gets); every other light in `coll` ignores the floor.
    The spot's cone fades out before the frame edge, so the shadow never gets cut."""
    tag = floor.name
    no_floor = bpy.data.collections.new(tag + '_NotFloor')
    no_floor.objects.link(floor)
    no_floor.collection_objects[0].light_linking.link_state = 'EXCLUDE'
    for ob in list(coll.objects):
        if ob.type == 'LIGHT':
            ob.light_linking.receiver_collection = no_floor
    only = bpy.data.collections.new(tag + '_OnlyFloor')
    only.objects.link(floor)
    only.collection_objects[0].light_linking.link_state = 'INCLUDE'
    c = Vector(center)
    s2 = scale * scale
    height *= scale
    sb = bpy.data.lights.new(tag + '_ShadowSpot', 'SPOT')
    sb.energy = spot_w * s2
    sb.shadow_soft_size = soft * scale
    sb.spot_size = math.radians(cone)
    sb.spot_blend = 1.0
    so = bpy.data.objects.new(tag + '_ShadowSpot', sb)
    coll.objects.link(so)
    so.location = (c.x, c.y - 0.2 * scale, floor.location.z + height)
    so.visible_camera = False
    so.visible_glossy = False
    so.light_linking.receiver_collection = only
    lift = area_light(tag + '_Lift', coll, (c.x, c.y, floor.location.z + 7.0 * scale), (c.x, c.y, floor.location.z),
                      24.0 * scale, 24.0 * scale, lift_w * s2, (1, 1, 1), spread=180, glossy=False)
    lift.data.use_shadow = False
    lift.data.cycles.use_multiple_importance_sampling = False
    lift.light_linking.receiver_collection = only
    return so, lift


# ================================================================ from lincotech common.py
def bump(f, a, b, c, d):
    """0 before a, eased up to 1 by b, 1 until c, eased down to 0 by d."""
    return ramp(f, a, b) * (1.0 - ramp(f, c, d))


def ctrl(nt, name, value):
    """A Value node apply(f) animates (found again by name); returns its output socket."""
    n = nt.nodes.new('ShaderNodeValue')
    n.name = n.label = name
    n.outputs[0].default_value = value
    return n.outputs[0]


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
            fade=False, aniso=0.0, sheen=0.0):
    """Principled material. fade=True adds a CTRL_alpha value (1 = opaque) apply(f) animates (Transparent mix);
    fade='holdout' mixes with HOLDOUT instead (no alpha grain)."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    p = principled(N, color, metal, rough, spec, coat, coat_rough, emission, strength, aniso)
    if sheen:
        p.inputs['Sheen Weight'].default_value = sheen
        p.inputs['Sheen Roughness'].default_value = 0.4
    if rough_var or bump:
        noise_rough(N, L, p, rough, rough_var, noise_scale, stretch, bump, bump_dist)
    sh = p.outputs['BSDF']
    if fade:
        a = ctrl(nt, 'CTRL_alpha', 1.0)
        # fade='holdout' (REVIEW2 item 5): deterministic alpha, no grain; the part must fade over empty space
        tr = N.new('ShaderNodeHoldout' if fade == 'holdout' else 'ShaderNodeBsdfTransparent')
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


def _bm_object(name, bm, mat, coll):
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    if mat is not None:
        me.materials.append(mat)
    return ob


def box(name, size, loc, mat, coll, bevel=0.0, segs=2, parent=None):
    """Axis-aligned box: size (x, y, z), centre loc. A bevel modifier rounds the edges."""
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * size[0], v.co.y * size[1], v.co.z * size[2]))
    ob = _bm_object(name, bm, mat, coll)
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
    if parent is not None:
        ob.parent = parent
    return ob


def box_minmax(name, lo, hi, mat, coll, bevel=0.0, segs=2, parent=None):
    lo, hi = Vector(lo), Vector(hi)
    return box(name, tuple(hi - lo), tuple((hi + lo) / 2), mat, coll, bevel, segs, parent)


def cyl(name, r, depth, loc, axis, mat, coll, verts=32, smooth_=True, r2=None, parent=None, bevel=0.0):
    """Cylinder (or cone when r2 is given) along 'X', 'Y' or 'Z', centred at loc."""
    from mathutils import Euler
    bm = bmesh.new()
    bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=verts, radius1=r,
                          radius2=r if r2 is None else r2, depth=depth)
    rot = {'X': (0, math.pi / 2, 0), 'Y': (math.pi / 2, 0, 0), 'Z': (0, 0, 0)}[axis]
    M = Euler(rot).to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=M, verts=bm.verts)
    ob = _bm_object(name, bm, mat, coll)
    ob.location = loc
    if bevel:
        b = ob.modifiers.new('bevel', 'BEVEL')
        b.width = bevel
        b.segments = 2
        b.limit_method = 'ANGLE'
    if smooth_:
        for p in ob.data.polygons:
            p.use_smooth = True
        ob.data.set_sharp_from_angle(angle=math.radians(50))
    if parent is not None:
        ob.parent = parent
    return ob


def torus(name, R, r, loc, axis, mat, coll, major=40, minor=12, parent=None):
    from mathutils import Euler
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
    rot = {'X': (0, math.pi / 2, 0), 'Y': (math.pi / 2, 0, 0), 'Z': (0, 0, 0)}[axis]
    bmesh.ops.transform(bm, matrix=Euler(rot).to_matrix().to_4x4(), verts=bm.verts)
    ob = _bm_object(name, bm, mat, coll)
    ob.location = loc
    for p in ob.data.polygons:
        p.use_smooth = True
    if parent is not None:
        ob.parent = parent
    return ob


def point_light(name, coll, loc, power, color, radius=0.05):
    d = bpy.data.lights.new(name, 'POINT')
    d.energy = power
    d.color = color
    d.shadow_soft_size = radius
    ob = bpy.data.objects.new(name, d)
    coll.objects.link(ob)
    ob.location = loc
    ob.visible_camera = False
    return ob


# ================================================================ new for GMT
def parent_keep(ob, parent):
    """Parent without moving the child in world space (child's loc/rot are in parent space)."""
    ob.parent = parent
    ob.matrix_parent_inverse = Matrix.Identity(4)
    return ob


def set_mesh(ob, bm):
    """Replace an object's mesh data from a bmesh (keeps materials). Per-frame geometry.
    A NEW mesh datablock every call (the old one is removed): the result never depends on what an
    earlier frame in the same process left in the datablock (REVIEW1 item 15)."""
    old = ob.data
    me = bpy.data.meshes.new(old.name.split('.')[0] + '_f')
    bm.to_mesh(me)
    bm.free()
    for m in old.materials:
        me.materials.append(m)
    me.update()
    ob.data = me
    if old.users == 0:
        bpy.data.meshes.remove(old)


def mask_group(name, kind='sphere', center=(0, 0, 0), radius=1.0, inner=0.86, p=3.0, axes=(1.0, 1.0)):
    """Shared shader node group: output Fac = 1 inside, smootherstep fall to 0 at the outline.

    kind 'sphere': world distance to centre / radius, fade from `inner` to 1.
    kind 'superellipse': world XY superellipse (axes ax, ay, exponent p), fade from `inner` to 1.
    The group holds Value nodes CX, CY, CZ, R, IN (sphere) or CX, CY, AX, AY, IN, P (superellipse)
    that set_mask() changes per frame; every material using the group follows."""
    ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.interface.new_socket('Fac', in_out='OUTPUT', socket_type='NodeSocketFloat')
    N, L = ng.nodes, ng.links
    go = N.new('NodeGroupOutput')

    def val(nm, v):
        n = N.new('ShaderNodeValue')
        n.name = n.label = nm
        n.outputs[0].default_value = v
        return n.outputs[0]
    geo = N.new('ShaderNodeNewGeometry')
    cx, cy = val('CX', center[0]), val('CY', center[1])
    if kind == 'sphere':
        cz, r = val('CZ', center[2]), val('R', radius)
        comb = N.new('ShaderNodeCombineXYZ')
        L.new(cx, comb.inputs[0]); L.new(cy, comb.inputs[1]); L.new(cz, comb.inputs[2])
        dv = N.new('ShaderNodeVectorMath'); dv.operation = 'DISTANCE'
        L.new(geo.outputs['Position'], dv.inputs[0]); L.new(comb.outputs[0], dv.inputs[1])
        d = mnode(N, L, 'DIVIDE', dv.outputs['Value'], r)
    else:
        ax, ay, pp = val('AX', axes[0]), val('AY', axes[1]), val('P', p)
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(geo.outputs['Position'], sep.inputs[0])
        tx = mnode(N, L, 'POWER', mnode(N, L, 'ABSOLUTE', mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', sep.outputs['X'], cx), ax)), pp)
        ty = mnode(N, L, 'POWER', mnode(N, L, 'ABSOLUTE', mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', sep.outputs['Y'], cy), ay)), pp)
        d = mnode(N, L, 'POWER', mnode(N, L, 'ADD', tx, ty), mnode(N, L, 'DIVIDE', 1.0, pp))
    inn = val('IN', inner)
    t = mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', 1.0, d), mnode(N, L, 'SUBTRACT', 1.0, inn), clamp_=True)
    # smootherstep t^3 (t (6t - 15) + 10)
    t3 = mnode(N, L, 'POWER', t, 3.0)
    poly = mnode(N, L, 'ADD', mnode(N, L, 'MULTIPLY', t, mnode(N, L, 'SUBTRACT', mnode(N, L, 'MULTIPLY', t, 6.0), 15.0)), 10.0)
    L.new(mnode(N, L, 'MULTIPLY', t3, poly, clamp_=True), go.inputs[0])
    return ng


def open_front_mask_group(name, cx=0.0, yc=0.0, ax=1.0, ay=1.0, p=4.0, inner=0.94):
    """World-XY patch mask that is OPEN toward -Y (REVIEW2 item 1: a die with a real front edge): in front of
    y = YC only |x - CX| / AX counts, behind it a superellipse of (|x - CX| / AX, (y - YC) / AY) with
    exponent P. Fac = 1 inside, smootherstep to 0 at d = 1, fade from IN. Value nodes CX, YC, AX, AY, P, IN."""
    ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.interface.new_socket('Fac', in_out='OUTPUT', socket_type='NodeSocketFloat')
    N, L = ng.nodes, ng.links
    go = N.new('NodeGroupOutput')

    def val(nm, v):
        n = N.new('ShaderNodeValue')
        n.name = n.label = nm
        n.outputs[0].default_value = v
        return n.outputs[0]
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Position'], sep.inputs[0])
    cxn, ycn, axn, ayn, pp = val('CX', cx), val('YC', yc), val('AX', ax), val('AY', ay), val('P', p)
    tx = mnode(N, L, 'POWER', mnode(N, L, 'ABSOLUTE', mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', sep.outputs['X'], cxn), axn)), pp)
    dy = mnode(N, L, 'MAXIMUM', mnode(N, L, 'SUBTRACT', sep.outputs['Y'], ycn), 0.0)
    ty = mnode(N, L, 'POWER', mnode(N, L, 'DIVIDE', dy, ayn), pp)
    d = mnode(N, L, 'POWER', mnode(N, L, 'ADD', tx, ty), mnode(N, L, 'DIVIDE', 1.0, pp))
    inn = val('IN', inner)
    t = mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', 1.0, d), mnode(N, L, 'SUBTRACT', 1.0, inn), clamp_=True)
    t3 = mnode(N, L, 'POWER', t, 3.0)
    poly = mnode(N, L, 'ADD', mnode(N, L, 'MULTIPLY', t, mnode(N, L, 'SUBTRACT', mnode(N, L, 'MULTIPLY', t, 6.0), 15.0)), 10.0)
    L.new(mnode(N, L, 'MULTIPLY', t3, poly, clamp_=True), go.inputs[0])
    return ng


def screen_mask_group(name, lens, ax=0.40, ay=0.31, p=2.5, inner=0.86, x0=0.0, y0=0.0):
    """VIEW-ALIGNED patch mask (REVIEW1 item 2): a superellipse in screen space, so every surface at the
    same pixel gets the same value (no holes where a near object leaves the patch in front of a far one).
    Camera Data 'View Vector' (camera space, +z forward) -> tan coordinates (x/z, y/z) -> fractions of the
    frame WIDTH (x lens / 36 mm sensor). Fac = 1 inside, smootherstep to 0 at
    ((|u - X0| / AX)^P + (|v - Y0| / AY)^P)^(1/P) = 1, fade from IN. Value nodes K (lens / 36), AX, AY, P, IN,
    X0, Y0 can be changed per frame with set_mask()."""
    ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.interface.new_socket('Fac', in_out='OUTPUT', socket_type='NodeSocketFloat')
    N, L = ng.nodes, ng.links
    go = N.new('NodeGroupOutput')

    def val(nm, v):
        n = N.new('ShaderNodeValue')
        n.name = n.label = nm
        n.outputs[0].default_value = v
        return n.outputs[0]
    cd = N.new('ShaderNodeCameraData')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(cd.outputs['View Vector'], sep.inputs[0])
    k = val('K', lens / 36.0)
    iz = mnode(N, L, 'DIVIDE', k, mnode(N, L, 'MAXIMUM', mnode(N, L, 'ABSOLUTE', sep.outputs['Z']), 1e-6))
    u = mnode(N, L, 'MULTIPLY', sep.outputs['X'], iz)
    v = mnode(N, L, 'MULTIPLY', sep.outputs['Y'], iz)
    axn, ayn, pp = val('AX', ax), val('AY', ay), val('P', p)
    x0n, y0n = val('X0', x0), val('Y0', y0)
    tx = mnode(N, L, 'POWER', mnode(N, L, 'ABSOLUTE', mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', u, x0n), axn)), pp)
    ty = mnode(N, L, 'POWER', mnode(N, L, 'ABSOLUTE', mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', v, y0n), ayn)), pp)
    d = mnode(N, L, 'POWER', mnode(N, L, 'ADD', tx, ty), mnode(N, L, 'DIVIDE', 1.0, pp))
    inn = val('IN', inner)
    t = mnode(N, L, 'DIVIDE', mnode(N, L, 'SUBTRACT', 1.0, d), mnode(N, L, 'SUBTRACT', 1.0, inn), clamp_=True)
    t3 = mnode(N, L, 'POWER', t, 3.0)
    poly = mnode(N, L, 'ADD', mnode(N, L, 'MULTIPLY', t, mnode(N, L, 'SUBTRACT', mnode(N, L, 'MULTIPLY', t, 6.0), 15.0)), 10.0)
    L.new(mnode(N, L, 'MULTIPLY', t3, poly, clamp_=True), go.inputs[0])
    return ng


BOX_FAR = 1.0e5


def box_fade_group(name, ref=None):
    """OBJECT-AXIS fades (REVIEW3 item 1, replaces the screen-space patch): Fac = product of smoothstep ramps along
    the X, Y and Z axes of `ref`'s local space (world space when ref is None): 0 at X0 -> 1 at X0 + X0W and 1 at
    X1 - X1W -> 0 at X1, the same for Y and Z. Every part therefore fades along its own length (the parts of a set
    are axis-aligned with ref), and the shape of the parts, not a vignette, defines the frame. Value nodes X0, X0W,
    X1, X1W, Y0, ..., Z1W are set per frame with set_mask(); the defaults (+-BOX_FAR) mean no fade."""
    ng = bpy.data.node_groups.new(name, 'ShaderNodeTree')
    ng.interface.new_socket('Fac', in_out='OUTPUT', socket_type='NodeSocketFloat')
    N, L = ng.nodes, ng.links
    go = N.new('NodeGroupOutput')

    def val(nm, v):
        n = N.new('ShaderNodeValue')
        n.name = n.label = nm
        n.outputs[0].default_value = v
        return n.outputs[0]
    if ref is not None:
        tc = N.new('ShaderNodeTexCoord')
        tc.object = ref
        pos = tc.outputs['Object']
    else:
        pos = N.new('ShaderNodeNewGeometry').outputs['Position']
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(pos, sep.inputs[0])
    fac = None
    for ax in ('X', 'Y', 'Z'):
        c = sep.outputs[ax]
        for side in (0, 1):
            b = val('%s%d' % (ax, side), -BOX_FAR if side == 0 else BOX_FAR)
            w = val('%s%dW' % (ax, side), 1.0)
            d = mnode(N, L, 'SUBTRACT', c, b) if side == 0 else mnode(N, L, 'SUBTRACT', b, c)
            t = mnode(N, L, 'DIVIDE', d, mnode(N, L, 'MAXIMUM', w, 1e-6), clamp_=True)
            s = mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', t, t), mnode(N, L, 'SUBTRACT', 3.0, mnode(N, L, 'MULTIPLY', t, 2.0)))
            fac = s if fac is None else mnode(N, L, 'MULTIPLY', fac, s)
    L.new(fac, go.inputs[0])
    return ng


def project_ok(cam, pts, su, sv):
    """True if every world point projects inside |u| <= su, |v| <= sv (fractions of the frame WIDTH, screen_xy)."""
    mw = Matrix.LocRotScale(cam.location, cam.rotation_quaternion, Vector((1, 1, 1))).inverted()
    k = cam.data.lens / 36.0
    for p in pts:
        q = mw @ p
        if q.z > -1e-6:
            return False
        if abs(q.x / -q.z * k) > su or abs(q.y / -q.z * k) > sv:
            return False
    return True


def box_faces(lo, hi, skip=()):
    """The six faces of an axis box as (lo, hi, normal) for FadeFit; `skip` names faces never seen ('-z', '+x', ...)."""
    out = []
    for i, ax in enumerate('xyz'):
        for sgn in (-1, 1):
            if ('%s%s' % ('-' if sgn < 0 else '+', ax)) in skip:
                continue
            l2, h2 = list(lo), list(hi)
            v = lo[i] if sgn < 0 else hi[i]
            l2[i] = h2[i] = v
            n = [0.0, 0.0, 0.0]
            n[i] = float(sgn)
            out.append((tuple(l2), tuple(h2), tuple(n)))
    return out


class FadeFit:
    """Bounds of a box_fade_group() (alpha-0 positions) so that every FRONT-FACING face of a set of parts, clipped by
    the bounds, projects inside a safe rectangle (|u| <= safe[0], |v| <= safe[1], fractions of the frame WIDTH).

    faces:  [(lo, hi, normal)] axis-aligned rectangles in the ref frame (box_faces()); normal None = always tested.
    search: {'X0': (inner, outer), ...}: each bound moves from `inner` (always kept) toward `outer` (no fade).
    solve(): one pass growing all bounds together, then each bound pushed outward on its own (bisection; the clipped
    faces only grow when a bound moves out, and the safe region is a convex view pyramid, so the tests are monotone).
    table(): the solution sampled along the shot's camera path, made safe AND continuous in time: a running
    min (least outward) over +-k samples, then a truncated gaussian over the same support (never more outward than
    the per-sample solution), so a real edge leaving the frame starts its fade a few frames early instead of popping."""

    def __init__(self, faces, search, safe=(0.41, 0.30), scale=1.0, steps=16, passes=2, inset=0.0, uniform=True):
        import numpy as np
        self.np = np
        self.faces = faces
        self.search = search
        self.names = list(search)
        self.safe = safe
        self.scale = scale
        self.steps = steps
        self.passes = passes
        self.inset = inset          # test the bounds moved inward by inset x fade width (alpha there ~0.1 for 0.2)
        self.uniform = uniform      # first pass grows all bounds together (else: strict priority = dict order)
        self.widths = {}

    def _ok(self, b, facing, R, t, k):
        np = self.np
        idx = {'X': 0, 'Y': 1, 'Z': 2}
        pts = []
        for (lo, hi, n), fa in zip(self.faces, facing):
            if not fa:
                continue
            lo, hi = list(lo), list(hi)
            ok = True
            for nm, v in b.items():
                i = idx[nm[0]]
                # a face perpendicular to the fade axis has ONE alpha: it is tested as soon as it is visible at all
                # (so it is either inside the safe area or gone, never a half-transparent slab); faces along the
                # axis use the soft inset (their far end and corners are already faint)
                ins = 0.05 if lo[i] == hi[i] else self.inset
                dv = ins * self.widths.get(nm, 0.0)
                v = v + dv if nm[1] == '0' else v - dv
                if nm[1] == '0':
                    if hi[i] <= v:
                        ok = False
                        break
                    lo[i] = max(lo[i], v)
                else:
                    if lo[i] >= v:
                        ok = False
                        break
                    hi[i] = min(hi[i], v)
            if not ok:
                continue
            for x in {lo[0], hi[0]}:
                for y in {lo[1], hi[1]}:
                    for z in {lo[2], hi[2]}:
                        pts.append((x, y, z))
        if not pts:
            return True
        P = np.asarray(pts) * self.scale
        q = P @ R.T + t
        if (q[:, 2] > -1e-6).any():
            return False
        u = np.abs(q[:, 0] / -q[:, 2] * k)
        v = np.abs(q[:, 1] / -q[:, 2] * k)
        return bool((u <= self.safe[0]).all() and (v <= self.safe[1]).all())

    def solve(self, cam, widths=None):
        """cam: camera object (location / rotation_quaternion / lens already set for the frame); widths: fade
        width per bound (used with inset)."""
        np = self.np
        self.widths = widths or {}
        mw = Matrix.LocRotScale(cam.location, cam.rotation_quaternion, Vector((1, 1, 1))).inverted()
        R = np.array([[mw[i][j] for j in range(3)] for i in range(3)])
        t = np.array([mw[i][3] for i in range(3)])
        k = cam.data.lens / 36.0
        cpos = Vector(cam.location) / self.scale
        facing = []
        for lo, hi, n in self.faces:
            if n is None:
                facing.append(True)
                continue
            c = Vector(((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2))
            facing.append(Vector(n).dot(cpos - c) > 0.0)
        S = self.search
        at = lambda s: {nm: S[nm][0] + (S[nm][1] - S[nm][0]) * s for nm in self.names}
        if self._ok(at(1.0), facing, R, t, k):
            return at(1.0)
        lo_s, hi_s = 0.0, 1.0
        for _ in range(self.steps if self.uniform else 0):
            m = 0.5 * (lo_s + hi_s)
            if self._ok(at(m), facing, R, t, k):
                lo_s = m
            else:
                hi_s = m
        b = at(lo_s)
        for _ in range(self.passes):
            for nm in self.names:
                tb = dict(b)
                tb[nm] = S[nm][1]
                if self._ok(tb, facing, R, t, k):
                    b[nm] = S[nm][1]
                    continue
                lo_, hi_ = b[nm], S[nm][1]
                for _ in range(self.steps):
                    m = 0.5 * (lo_ + hi_)
                    tb[nm] = m
                    if self._ok(tb, facing, R, t, k):
                        lo_ = m
                    else:
                        hi_ = m
                b[nm] = lo_
        return b

    def table(self, place, f0, f1, step=0.5, k=6):
        """place(f) poses the camera for frame f and returns (camera, widths). Returns (frames, {name: values})."""
        np = self.np
        n = int(round((f1 - f0) / step))
        fs = [f0 + step * i for i in range(-2 * k, n + 1 + 2 * k)]
        raw = {nm: [] for nm in self.names}
        for f in fs:
            b = self.solve(*place(min(max(f, f0), f1)))
            for nm in self.names:
                raw[nm].append(b[nm])
        g = np.exp(-0.5 * (np.arange(-k, k + 1) / (k / 2.0)) ** 2)
        g /= g.sum()
        out = {}
        for nm in self.names:
            sgn = 1.0 if self.search[nm][1] > self.search[nm][0] else -1.0
            a = np.asarray(raw[nm]) * sgn                          # outwardness
            mn = np.array([a[max(0, i - k):i + k + 1].min() for i in range(len(a))])
            sm = np.array([(mn[i - k:i + k + 1] * g).sum() for i in range(k, len(a) - k)])
            out[nm] = list(sm * sgn)
        return fs[k:len(fs) - k], out


def table_at(tab, f):
    """Linear interpolation of a FadeFit.table() result at frame f -> {name: value}."""
    fs, vals = tab
    if f <= fs[0]:
        return {nm: v[0] for nm, v in vals.items()}
    if f >= fs[-1]:
        return {nm: v[-1] for nm, v in vals.items()}
    step = fs[1] - fs[0]
    i = min(int((f - fs[0]) / step), len(fs) - 2)
    t = (f - fs[i]) / step
    return {nm: v[i] + (v[i + 1] - v[i]) * t for nm, v in vals.items()}


def screen_xy(cam, p):
    """Screen position of world point p as fractions of the frame WIDTH from the centre (u right, v up),
    the same convention as screen_mask_group(). Uses the camera's loc / rot directly (no depsgraph)."""
    mw = Matrix.LocRotScale(cam.location, cam.rotation_quaternion, Vector((1, 1, 1)))
    q = mw.inverted() @ Vector(p)
    k = cam.data.lens / 36.0
    return q.x / -q.z * k, q.y / -q.z * k


def mat_glow_gauss(name, core=(0.95, 0.99, 1.0), halo=(0.04, 0.58, 0.74), strength=6.0, sigma=0.42, core_sigma=0.22,
                   alpha=1.0):
    """Camera-facing gaussian glow for a sphere: rho = screen radius / sphere radius (from N . I), alpha =
    CTRL_level x exp(-(rho / sigma)^2), colour = halo, white core where exp(-(rho / core_sigma)^2) is high.
    No disc edge (the sphere silhouette is at alpha ~0); reads on both page colours."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = ctrl(nt, 'CTRL_level', 1.0)
    g = N.new('ShaderNodeNewGeometry')
    dp = N.new('ShaderNodeVectorMath'); dp.operation = 'DOT_PRODUCT'
    L.new(g.outputs['Normal'], dp.inputs[0]); L.new(g.outputs['Incoming'], dp.inputs[1])
    rho2 = mnode(N, L, 'SUBTRACT', 1.0, mnode(N, L, 'MULTIPLY', dp.outputs['Value'], dp.outputs['Value']), clamp_=True)
    gs = mnode(N, L, 'EXPONENT', mnode(N, L, 'MULTIPLY', rho2, -1.0 / (sigma * sigma)))
    gc = mnode(N, L, 'EXPONENT', mnode(N, L, 'MULTIPLY', rho2, -1.0 / (core_sigma * core_sigma)))
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*halo, 1)
    mixc.inputs['B'].default_value = (*core, 1)
    L.new(mnode(N, L, 'MULTIPLY', gc, mnode(N, L, 'MINIMUM', lvl, 1.0)), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', gs, strength), lvl), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', gs, lvl), alpha, clamp_=True), mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def mat_alpha(mat, value=1.0):
    """Wrap a material's surface with a CTRL_alpha time fade (1 = as before, 0 = gone)."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    a = ctrl(nt, 'CTRL_alpha', value)
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(a, mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def set_mask(ng, **vals):
    for k, v in vals.items():
        ng.nodes[k].outputs[0].default_value = float(v)


def apply_mask(mat, ng, holdout=True):
    """Mix the material's surface with HOLDOUT (opaque parts) or Transparent (glass, glows) by the
    mask group's Fac: outside the mask the surface is gone."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    g = N.new('ShaderNodeGroup')
    g.node_tree = ng
    tr = N.new('ShaderNodeHoldout' if holdout else 'ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(g.outputs[0], mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def mat_glow(name, core=(0.95, 0.99, 1.0), halo=(0.04, 0.58, 0.74), strength=6.0, power=2.2):
    """Soft glow for small spheres / tubes: bright core facing the camera, saturated halo toward
    the silhouette, alpha falling off with the facing ratio (reads on dark and light pages).
    CTRL_level scales strength and alpha (0 = gone)."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = ctrl(nt, 'CTRL_level', 1.0)
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    face = mnode(N, L, 'SUBTRACT', 1.0, lw.outputs['Facing'])          # 1 at centre, 0 at rim
    facep = mnode(N, L, 'POWER', face, power)
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    mixc.inputs['A'].default_value = (*halo, 1)
    mixc.inputs['B'].default_value = (*core, 1)
    L.new(mnode(N, L, 'POWER', face, power * 2.2), mixc.inputs['Factor'])
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', facep, strength), lvl), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'POWER', face, power * 0.6), lvl, clamp_=True), mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def mat_line(name, color=(0.06, 0.62, 0.74), strength=3.0, alpha=1.0):
    """Flat emissive line (outlines, trails, glints) with CTRL_level (strength and alpha) and an
    optional U gradient: CTRL_u0..CTRL_u1 maps UV.x to alpha (head bright, tail faint)."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lvl = ctrl(nt, 'CTRL_level', 1.0)
    tail = ctrl(nt, 'CTRL_tail', 1.0)      # alpha at UV.x = 0 (tail); 1 = uniform
    uvn = N.new('ShaderNodeUVMap')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(uvn.outputs[0], sep.inputs[0])
    g = mnode(N, L, 'ADD', tail, mnode(N, L, 'MULTIPLY', sep.outputs['X'], mnode(N, L, 'SUBTRACT', 1.0, tail)))
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*color, 1)
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', lvl, strength), g), em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mnode(N, L, 'MULTIPLY', mnode(N, L, 'MULTIPLY', lvl, alpha), g, clamp_=True), mix.inputs['Fac'])
    L.new(tr.outputs[0], mix.inputs[1])
    L.new(em.outputs[0], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return m


def tube_bm(path, radius, seg=10, closed=False, radii=None):
    """bmesh tube along a polyline of Vectors; UV.x = normalised arc length. radii: per point."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    n = len(path)
    if n < 2:
        return bm
    lens = [0.0]
    for a, b in zip(path, path[1:]):
        lens.append(lens[-1] + (b - a).length)
    total = max(lens[-1], 1e-9)
    rings = []
    prev = None
    for i, p in enumerate(path):
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)])
        if t.length < 1e-12:
            t = Vector((1, 0, 0))
        t.normalize()
        if prev is None:
            ref = Vector((0, 0, 1)) if abs(t.z) < 0.9 else Vector((1, 0, 0))
            nrm = (ref - t * ref.dot(t)).normalized()
        else:
            nrm = (prev - t * prev.dot(t))
            nrm = nrm.normalized() if nrm.length > 1e-9 else prev
        prev = nrm
        bi = t.cross(nrm)
        r = radii[i] if radii else radius
        rings.append([bm.verts.new(p + (nrm * math.cos(2 * math.pi * k / seg) + bi * math.sin(2 * math.pi * k / seg)) * r)
                      for k in range(seg)])
    for i in range(n - 1):
        for k in range(seg):
            k2 = (k + 1) % seg
            f = bm.faces.new((rings[i][k], rings[i][k2], rings[i + 1][k2], rings[i + 1][k]))
            for loop, ii in zip(f.loops, (i, i, i + 1, i + 1)):
                loop[uv].uv = (lens[ii] / total, 0.0)
            f.smooth = True
    return bm


def ribbon_bm(path, width, normal=(0, 0, 1), uv_from=0.0):
    """Flat strip along a polyline, lying in the plane with the given normal; UV.x = arc length 0..1."""
    bm = bmesh.new()
    uv = bm.loops.layers.uv.new('UVMap')
    n = len(path)
    lens = [0.0]
    for a, b in zip(path, path[1:]):
        lens.append(lens[-1] + (b - a).length)
    total = max(lens[-1], 1e-9)
    nv = Vector(normal)
    pairs = []
    for i, p in enumerate(path):
        t = (path[min(i + 1, n - 1)] - path[max(i - 1, 0)]).normalized()
        s = t.cross(nv)
        if s.length < 1e-9:
            s = Vector((0, 1, 0))
        s.normalize()
        pairs.append((bm.verts.new(p - s * width / 2), bm.verts.new(p + s * width / 2)))
    for i in range(n - 1):
        f = bm.faces.new((pairs[i][0], pairs[i + 1][0], pairs[i + 1][1], pairs[i][1]))
        for loop, (ii, side) in zip(f.loops, ((i, 0), (i + 1, 0), (i + 1, 1), (i, 1))):
            loop[uv].uv = (uv_from + (1 - uv_from) * lens[ii] / total, side)
        f.smooth = True
    return bm


def mat_fade_u(mat, u0=0.0, u1=0.35, invert=False):
    """Multiply a material's surface by an alpha ramp along UV.x (0 -> 1 between u0 and u1, or
    1 -> 0 when invert): ribbons and cables that fade out before the frame edge."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    uvn = N.new('ShaderNodeUVMap')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(uvn.outputs[0], sep.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = u1 if invert else u0
    mr.inputs['From Max'].default_value = u0 if invert else u1
    L.new(sep.outputs['X'], mr.inputs['Value'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(mr.outputs['Result'], mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def mat_fade_axis(mat, axis='Z', a=0.0, b=1.0, coord='Object'):
    """Alpha ramp along an object (or world) axis: 1 at a, 0 at b (smoothstep)."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    if coord == 'World':
        g = N.new('ShaderNodeNewGeometry')
        vec = g.outputs['Position']
    else:
        tc = N.new('ShaderNodeTexCoord')
        vec = tc.outputs['Object']
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(vec, sep.inputs[0])
    mr = N.new('ShaderNodeMapRange'); mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = b
    mr.inputs['From Max'].default_value = a
    L.new(sep.outputs[axis], mr.inputs['Value'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(mr.outputs['Result'], mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(src, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return mat


def mat_clear(name, tint=(0.92, 0.98, 1.0), alpha=0.05, gloss=0.9, rough=0.03, edge=0.0, edge_color=(0.75, 0.85, 0.9)):
    """Deterministic clear glass for small parts (no refraction, so no alpha noise on the light page):
    tinted Transparent + Fresnel-weighted Glossy; optional `edge` adds a faint diffuse body toward grazing
    angles so the block's silhouette reads on both pages."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    gl = N.new('ShaderNodeBsdfGlossy')
    gl.inputs['Roughness'].default_value = rough
    fr = N.new('ShaderNodeFresnel')
    fr.inputs['IOR'].default_value = 1.47
    gcol = mnode(N, L, 'MULTIPLY', fr.outputs[0], gloss)
    cm = N.new('ShaderNodeCombineColor')
    for k in range(3):
        L.new(gcol, cm.inputs[k])
    L.new(cm.outputs[0], gl.inputs['Color'])
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = tuple(c * (1 - alpha) for c in tint) + (1,)
    add = N.new('ShaderNodeAddShader')
    L.new(tr.outputs[0], add.inputs[0])
    L.new(gl.outputs[0], add.inputs[1])
    sh = add.outputs[0]
    if edge:
        lw = N.new('ShaderNodeLayerWeight')
        lw.inputs['Blend'].default_value = 0.35
        df = N.new('ShaderNodeBsdfDiffuse')
        df.inputs['Color'].default_value = (*edge_color, 1)
        mx = N.new('ShaderNodeMixShader')
        L.new(mnode(N, L, 'MULTIPLY', lw.outputs['Facing'], edge, clamp_=True), mx.inputs['Fac'])
        L.new(sh, mx.inputs[1])
        L.new(df.outputs[0], mx.inputs[2])
        sh = mx.outputs[0]
    L.new(sh, out.inputs['Surface'])
    return m


def emitter_only(ob, glossy=True):
    """A glow object that must not light its surroundings (no diffuse visibility, no shadow): keeps
    emitters from brightening nearby surfaces into light planes and from adding noise."""
    ob.visible_diffuse = False
    ob.visible_shadow = False
    if not glossy:
        ob.visible_glossy = False
    return ob


def mat_ill_glass(name, body=(0.55, 0.78, 0.84), base_alpha=0.08, rim_alpha=0.55, base_emit=0.10, rim_emit=0.9,
                  spec=0.0):
    """Illustrative glass for close-ups: deterministic (no refraction, no world reflection), a faint
    pale-cyan body that thickens toward the silhouette (Fresnel-like rim), self-lit so it reads the same
    on the dark and the light page and never turns into a dark translucent smudge. Optional `spec`
    adds a weak sharp glossy for light highlights."""
    m = bpy.data.materials.new(name)
    nt, N, L = _nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    lw = N.new('ShaderNodeLayerWeight')
    lw.inputs['Blend'].default_value = 0.5
    rim = mnode(N, L, 'POWER', lw.outputs['Facing'], 2.2)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*body, 1)
    L.new(mnode(N, L, 'ADD', base_emit, mnode(N, L, 'MULTIPLY', rim, rim_emit - base_emit)), em.inputs['Strength'])
    sh = em.outputs[0]
    if spec:
        gl = N.new('ShaderNodeBsdfGlossy')
        gl.inputs['Roughness'].default_value = 0.06
        gl.inputs['Color'].default_value = (spec, spec, spec, 1)
        ad = N.new('ShaderNodeAddShader')
        L.new(sh, ad.inputs[0]); L.new(gl.outputs[0], ad.inputs[1])
        sh = ad.outputs[0]
    tr = N.new('ShaderNodeBsdfTransparent')
    mx = N.new('ShaderNodeMixShader')
    L.new(mnode(N, L, 'ADD', base_alpha, mnode(N, L, 'MULTIPLY', rim, rim_alpha - base_alpha), clamp_=True), mx.inputs['Fac'])
    L.new(tr.outputs[0], mx.inputs[1])
    L.new(sh, mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m


def velocity(fn, f, h=0.5):
    """|d fn / df| by a central difference (fn: frame -> float)."""
    return abs(fn(f + h) - fn(f - h)) / (2 * h)
