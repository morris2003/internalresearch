"""Shared helpers for the blender3 process sequence: easing, materials, lights, camera, particles.

Material and light code is adapted from ../blender/scene.py (copied, not imported).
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


def mat_emit(name, color, strength=3.0):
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


def studio_rig(coll, center=(0, 0, 0), scale=1.0, k=1.0, rims=True, prefix='', rot_z=0.0):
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
        L['cyan'] = area_light(prefix + 'RimCyan', coll, c + Vector((-6.0, 4.2, 1.6)) * s, c, 1.2 * s, 5.0 * s, 620 * p2, ACCENT_CYAN, spread=60)
        L['violet'] = area_light(prefix + 'RimViolet', coll, c + Vector((6.0, 4.2, 1.8)) * s, c, 1.2 * s, 5.0 * s, 620 * p2, ACCENT_VIOLET, spread=60)
        L['back'] = area_light(prefix + 'Back', coll, c + Vector((0.0, 5.5, 4.6)) * s, c, 9.0 * s, 1.2 * s, 300 * p2, (0.96, 0.98, 1.0), spread=90)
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


def contact_shadow(coll, floor, center, height=3.6, spot_w=2600.0, lift_w=3500.0, cone=78.0, soft=1.5):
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
    sb = bpy.data.lights.new(tag + '_ShadowSpot', 'SPOT')
    sb.energy = spot_w
    sb.shadow_soft_size = soft
    sb.spot_size = math.radians(cone)
    sb.spot_blend = 1.0
    so = bpy.data.objects.new(tag + '_ShadowSpot', sb)
    coll.objects.link(so)
    so.location = (c.x, c.y - 0.2, floor.location.z + height)
    so.visible_camera = False
    so.visible_glossy = False
    so.light_linking.receiver_collection = only
    lift = area_light(tag + '_Lift', coll, (c.x, c.y, floor.location.z + 7.0), (c.x, c.y, floor.location.z),
                      24.0, 24.0, lift_w, (1, 1, 1), spread=180, glossy=False)
    lift.data.use_shadow = False
    lift.data.cycles.use_multiple_importance_sampling = False
    lift.light_linking.receiver_collection = only
    return so, lift
