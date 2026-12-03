"""Qflow hollow-fibre module: scroll-sequence scene for Cycles.

Builds the whole scene from the owner's GLB (materials, studio lights, camera,
shadow catcher, animation) so that every render starts from the same state.

    python scene.py                        # build and save qflow_seq.blend next to this file
    python scene.py --save /path/x.blend
    python scene.py --check-framing        # print projected bounds per frame

One set of frames serves both page themes (dark #080b13 and light #f3f5f9): the
frames are transparent, glass is rendered as transparent, and the contact shadow
comes from a shadow catcher, so the page colour shows through everywhere.

render_seq.py imports build() from here.
"""
import argparse
import math
import os
import sys

import bpy  # must be imported before bmesh
import bmesh
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_GLB = os.path.normpath(os.path.join(HERE, '..', 'src', 'qflow.glb'))

FRAME_START, FRAME_END = 0, 87

# Stage table (inclusive frame ranges) - used by the report and by the writer.
STAGES = [
    (0, 16, 'Hero three-quarter view turns to a clean side view of the whole module and its label band'),
    (17, 38, 'Exploded view: both end-cap assemblies with axial and side ports move out along the axis; the label sleeve slides off'),
    (39, 58, 'Cut-away: the housing window opens left to right and reveals the mPES hollow-fibre bundle while the camera closes in'),
    (59, 75, 'Close view of the open fibre ends at the potting face: each fibre is a hollow tube'),
    (76, 87, 'Ease back to a three-quarter overview of the opened module'),
]

# ---------------------------------------------------------------- palette
ACCENT_CYAN = (0.27, 0.80, 0.85)      # linear-ish version of #8ce6ed
ACCENT_VIOLET = (0.58, 0.47, 1.00)    # linear-ish version of #c9b7ff

# orientation: GLB long axis is Z. World layout: module axis along +X, front is -Y.
# Angles below are in degrees, elevation positive = facing upward.
PORT_ELEVATION = -58.0     # side ports point down and toward the viewer
LABEL_ELEVATION = 10.0     # printed label faces the camera, slightly up
WINDOW_ELEVATION = 72.0    # cut-away window opens toward the upper front, so the cut edge crosses the bundle
WINDOW_FEATURE_ANGLE = -67.0   # centre of the cut-away window in GLB XY (from -152 to +18 deg)
FEATURE_FRONT_ANGLE = -90.0    # ports and label text centre in GLB XY

EXPLODE = 1.05             # axial travel of each end-cap assembly (GLB units)
SLEEVE_SLIDE = 1.9         # axial travel of the label sleeve (toward the plain end)
FLOOR_Z = -1.02            # shadow catcher height
END_KEY = 160.0            # watts of the close-up key at full strength
SHADOW_SPOT_W = 2600.0     # spot that draws the contact shadow (lights the catcher only)
FLOOR_LIFT = 3500.0        # unshadowed light on the catcher: higher = lighter contact shadow

CAP_PREFIXES = ('Molded end cap', 'Molded cap rim', 'Clear shoulder', 'Molding seam',
                'Axial connector neck', 'Axial connector grip', 'Axial port lip',
                'Side-use connector', 'Side connector lip')


# ---------------------------------------------------------------- helpers
def smootherstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def ramp(f, a, b):
    """Eased 0..1 between frames a and b."""
    if b <= a:
        return 1.0 if f >= b else 0.0
    return smootherstep((f - a) / (b - a))


def lerp(a, b, t):
    return a + (b - a) * t


def roll_for(feature_angle, elevation, root_roll):
    """Rotation about the GLB axis that makes a feature at feature_angle face `elevation`.

    With root = RotY(+90) the GLB direction at angle b maps to world (0, sin b, -cos b),
    which is the front at elevation e when b = -90 - e.
    """
    return (-90.0 - elevation - feature_angle) - root_roll


def new_empty(name, parent=None):
    e = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(e)
    e.empty_display_size = 0.3
    if parent is not None:
        e.parent = parent
    return e


def parent_keep(child, parent):
    """Re-parent a part so that its GLB-space transform becomes its transform inside `parent`."""
    mw = child.matrix_world.copy() if child.parent is None else child.matrix_basis.copy()
    child.parent = parent
    child.matrix_parent_inverse = Matrix.Identity(4)
    child.matrix_basis = mw


def weld_and_smooth(obj, angle=35.0):
    """Merge the GLB's split vertices so glass parts are closed solids, then smooth by angle."""
    me = obj.data
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    if me.has_custom_normals:
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(angle))
    me.update()


def add_bevel(obj, width=0.006, segments=2, angle=40):
    m = obj.modifiers.new('Bevel', 'BEVEL')
    m.width = width
    m.segments = segments
    m.limit_method = 'ANGLE'
    m.angle_limit = math.radians(angle)
    m.harden_normals = False
    return m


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


def mat_glass(name, tint=(0.95, 0.97, 0.98), rough=0.04, ior=1.58, shadow=0.86,
              coat=0.0, wipe=None):
    """Clear polymer: real refraction for camera rays, mostly transparent to shadow rays
    (so the fibres inside are lit directly and the module casts a light, believable shadow).

    wipe: None, 'panel' (visible where z > ctrl) or 'cutface' (visible where z < ctrl).
    """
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
    tr.inputs['Color'].default_value = (shadow, shadow, shadow * 1.0, 1)
    lp = N.new('ShaderNodeLightPath')
    mix = N.new('ShaderNodeMixShader')
    L.new(lp.outputs['Is Shadow Ray'], mix.inputs['Fac'])
    L.new(p.outputs['BSDF'], mix.inputs[1])
    L.new(tr.outputs['BSDF'], mix.inputs[2])
    last = mix
    if wipe:
        # object-space Z is the module axis; a soft band of width 2*w travels along it
        tc = N.new('ShaderNodeTexCoord')
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        ctrl = control_value(nt, 'CTRL_wipe', -4.0)
        w = 0.22
        lo = N.new('ShaderNodeMath'); lo.operation = 'SUBTRACT'; lo.inputs[1].default_value = w
        hi = N.new('ShaderNodeMath'); hi.operation = 'ADD'; hi.inputs[1].default_value = w
        L.new(ctrl.outputs[0], lo.inputs[0]); L.new(ctrl.outputs[0], hi.inputs[0])
        mr = N.new('ShaderNodeMapRange')
        mr.interpolation_type = 'SMOOTHSTEP'
        L.new(sep.outputs['Z'], mr.inputs['Value'])
        L.new(lo.outputs[0], mr.inputs['From Min'])
        L.new(hi.outputs[0], mr.inputs['From Max'])
        if wipe == 'panel':          # gone where z < ctrl
            mr.inputs['To Min'].default_value = 1.0
            mr.inputs['To Max'].default_value = 0.0
        else:                        # cut faces appear where z < ctrl
            mr.inputs['To Min'].default_value = 0.0
            mr.inputs['To Max'].default_value = 1.0
        tr2 = N.new('ShaderNodeBsdfTransparent')
        m2 = N.new('ShaderNodeMixShader')
        L.new(mr.outputs['Result'], m2.inputs['Fac'])
        L.new(mix.outputs[0], m2.inputs[1])
        L.new(tr2.outputs['BSDF'], m2.inputs[2])
        last = m2
    L.new(last.outputs[0], out.inputs['Surface'])
    return mat


def mat_solid(name, color, rough=0.5, coat=0.0, sheen=0.0, translucent=0.0, spec=0.5, bump=0.0):
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    if bump:
        # faint cast-resin unevenness so large flat faces are not plastic-perfect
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
    if coat:
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Coat Roughness'].default_value = 0.08
    if sheen:
        p.inputs['Sheen Weight'].default_value = sheen
        p.inputs['Sheen Roughness'].default_value = 0.5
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


def mat_label(image):
    mat = bpy.data.materials.new('Label sleeve (printed)')
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    tex = N.new('ShaderNodeTexImage')
    tex.image = image
    tex.interpolation = 'Cubic'
    uv = N.new('ShaderNodeUVMap')
    L.new(uv.outputs['UV'], tex.inputs['Vector'])
    # tame the paper white a touch so it does not clip against the studio key
    cc = N.new('ShaderNodeHueSaturation')
    cc.inputs['Value'].default_value = 0.93
    L.new(tex.outputs['Color'], cc.inputs['Color'])
    L.new(cc.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.58
    p.inputs['Specular IOR Level'].default_value = 0.35
    p.inputs['Sheen Weight'].default_value = 0.15
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    fade = control_value(nt, 'CTRL_fade', 0.0)
    L.new(fade.outputs[0], mix.inputs['Fac'])
    L.new(p.outputs['BSDF'], mix.inputs[1])
    L.new(tr.outputs['BSDF'], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def set_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


# ---------------------------------------------------------------- extra geometry
def make_window_panel(name, a0=-152.0, a1=18.0, r_in=0.5, r_out=0.53, z0=-2.465, z1=2.465, step=4.14):
    """Closed shell segment that fills the cut-away window of HousingCutaway exactly."""
    n = max(2, int(round((a1 - a0) / step)))
    bm = bmesh.new()
    rings = []
    for r in (r_out, r_in):
        row0, row1 = [], []
        for i in range(n + 1):
            a = math.radians(a0 + (a1 - a0) * i / n)
            row0.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z0)))
            row1.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z1)))
        rings.append((row0, row1))
    (o0, o1), (i0, i1) = rings
    for i in range(n):
        bm.faces.new((o0[i], o0[i + 1], o1[i + 1], o1[i]))       # outer
        bm.faces.new((i0[i + 1], i0[i], i1[i], i1[i + 1]))       # inner
        bm.faces.new((o0[i + 1], o0[i], i0[i], i0[i + 1]))       # end z0
        bm.faces.new((o1[i], o1[i + 1], i1[i + 1], i1[i]))       # end z1
    bm.faces.new((o0[0], o1[0], i1[0], i0[0]))                   # side a0
    bm.faces.new((o1[n], o0[n], i0[n], i1[n]))                   # side a1
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(35))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def make_cap_face(name, sign, n=128):
    """A shallow clear end wall that joins the axial port neck to the cap shoulder.

    The GLB end caps are open rings; a real cap is closed, and the wall keeps the
    axial port attached to its cap when the assembly is exploded.
    """
    r_in, r_out = 0.17, 0.475
    z_in, z_out = 2.665, 2.605        # outer surface: slightly domed toward the port
    t = 0.035
    prof = [(r_in, z_in), (r_out, z_out), (r_out, z_out - t), (r_in, z_in - t)]
    bm = bmesh.new()
    rings = []
    for (r, z) in prof:
        ring = []
        for i in range(n):
            a = 2 * math.pi * i / n
            ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), sign * z)))
        rings.append(ring)
    for k in range(4):
        A, B = rings[k], rings[(k + 1) % 4]
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((A[i], A[j], B[j], B[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(35))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


def make_potting_disc(name, sign, r=0.497, z_in=2.27, z_out=2.50, n=128):
    """Epoxy potting that fills the space between the fibres at each end.

    The GLB has only the potting ring; with the resin face in place the fibre
    ends read as hollow tubes set in a solid face, as on a real module.
    """
    bm = bmesh.new()
    rings = []
    for z in (z_in, z_out):
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), sign * z))
                      for i in range(n)])
    a, b = rings
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(a)
    bm.faces.new(b)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = len(p.vertices) == 4
    me.set_sharp_from_angle(angle=math.radians(35))
    ob = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(ob)
    return ob


LUMEN_SCALE = 1.22   # GLB lumen/OD ratio is ~0.49; the brochure gives 300/500 um = 0.6


def scale_lumens(bm, mat_index, k):
    """Widen each fibre's lumen (inner wall + inner edge of the end ring) about its own axis.

    Returns [(cx, cy, r)] in GLB space for every lumen, r being the new inner radius.
    """
    faces = [f for f in bm.faces if f.material_index == mat_index]
    vert_faces = {}
    for f in faces:
        for v in f.verts:
            vert_faces.setdefault(v.index, []).append(f)
    seen = set()
    holes = []
    for f0 in faces:
        if f0.index in seen:
            continue
        stack = [f0]
        seen.add(f0.index)
        verts = {}
        while stack:
            f = stack.pop()
            for v in f.verts:
                verts[v.index] = v
                for g in vert_faces[v.index]:
                    if g.index not in seen:
                        seen.add(g.index)
                        stack.append(g)
        vs = list(verts.values())
        cx = sum(v.co.x for v in vs) / len(vs)
        cy = sum(v.co.y for v in vs) / len(vs)
        for v in vs:
            v.co.x = cx + (v.co.x - cx) * k
            v.co.y = cy + (v.co.y - cy) * k
        r = sum(math.hypot(v.co.x - cx, v.co.y - cy) for v in vs) / len(vs)
        holes.append((cx, cy, r))
    return holes


def drill_holes(disc, holes, mat, z_bottom=2.30, z_top=2.62, seg=16):
    """Bore every lumen through the resin face so the fibre ends read as open tubes."""
    bm = bmesh.new()
    for (cx, cy, r) in holes:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r * 0.96,
                              radius2=r * 0.96, depth=z_top - z_bottom,
                              matrix=Matrix.Translation((cx, cy, (z_top + z_bottom) / 2)))
    me = bpy.data.meshes.new('LumenCutter')
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    cutter = bpy.data.objects.new('LumenCutter', me)
    bpy.context.scene.collection.objects.link(cutter)
    mod = disc.modifiers.new('Holes', 'BOOLEAN')
    mod.operation = 'DIFFERENCE'
    mod.solver = 'EXACT'
    mod.material_mode = 'TRANSFER'
    mod.object = cutter
    dg = bpy.context.evaluated_depsgraph_get()
    new_me = bpy.data.meshes.new_from_object(disc.evaluated_get(dg))
    old = disc.data
    disc.modifiers.remove(mod)
    disc.data = new_me
    bpy.data.meshes.remove(old)
    bpy.data.objects.remove(cutter)
    bpy.data.meshes.remove(me)
    for p in new_me.polygons:
        p.use_smooth = True
    new_me.set_sharp_from_angle(angle=math.radians(40))


# ---------------------------------------------------------------- lights
def area_light(name, loc, target, size, size_y, power, color, spread=180.0, shape='RECTANGLE',
               glossy=True, diffuse=True):
    d = bpy.data.lights.new(name, 'AREA')
    d.shape = shape
    d.size = size
    d.size_y = size_y
    d.energy = power
    d.color = color
    d.spread = math.radians(spread)
    ob = bpy.data.objects.new(name, d)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False
    ob.visible_glossy = glossy
    ob.visible_diffuse = diffuse
    return ob


def build_lights(variant, floor):
    k = 1.0
    warm = (1.0, 0.965, 0.93)
    # lights that must not throw long shadows onto the shadow catcher
    no_floor = bpy.data.collections.new('NotFloor')
    no_floor.objects.link(floor)
    no_floor.collection_objects[0].light_linking.link_state = 'EXCLUDE'
    L = {}
    # key: large soft box above front-left
    L['key'] = area_light('Key', (-2.6, -4.2, 4.6), (0.2, 0, -0.2), 5.0, 3.0, 1450 * k, warm, spread=120)
    # long overhead strip: the classic highlight running along a clear tube
    L['top'] = area_light('TopStrip', (0.0, -1.4, 4.4), (0.0, 0.0, 0.0), 10.0, 0.7, 520 * k, (1.0, 0.99, 0.98), spread=90)
    # low front fill so the glass and the shadow side of the fibres never crush to black
    L['fill'] = area_light('Fill', (2.5, -6.5, -0.4), (0, 0, 0), 6.0, 2.5, 260 * k, (0.92, 0.96, 1.0), spread=150)
    # accent rims: small side kickers that colour the end caps, behind left (cyan) and right (violet)
    L['cyan'] = area_light('RimCyan', (-6.5, 4.2, 1.6), (-0.6, 0, 0), 1.2, 5.0, 520 * k, ACCENT_CYAN, spread=60)
    L['violet'] = area_light('RimViolet', (6.5, 4.2, 1.8), (0.6, 0, 0), 1.2, 5.0, 520 * k, ACCENT_VIOLET, spread=60)
    # long strips behind the module: a cyan line along the upper edge of the clear housing
    # and a violet one along the lower edge (seen in reflection), plus a neutral top-back light
    L['edge_top'] = area_light('EdgeTopCyan', (0.0, 5.2, 2.7), (0, 0, 0), 11.0, 0.45, 300 * k, ACCENT_CYAN, spread=70)
    L['edge_low'] = area_light('EdgeLowViolet', (0.0, 5.2, -0.75), (0, 0, 0), 11.0, 0.45, 260 * k, ACCENT_VIOLET, spread=70)
    L['back'] = area_light('Back', (0.0, 5.5, 4.6), (0, 0, 0), 9.0, 1.2, 300 * k, (0.96, 0.98, 1.0), spread=90)
    # close-up key for the potting face (stage D only; animated)
    L['endkey'] = area_light('EndKey', (7.2, -3.4, 3.6), (2.5, 0.0, 0.0), 3.0, 3.0, 0.0, (1.0, 0.975, 0.95), spread=120)
    for key in L:
        L[key].light_linking.receiver_collection = no_floor
    # the shadow catcher sees only these two: a big overhead soft box (casts the contact
    # shadow) and an unshadowed sun whose strength sets how dense that shadow can get
    only_floor = bpy.data.collections.new('OnlyFloor')
    only_floor.objects.link(floor)
    only_floor.collection_objects[0].light_linking.link_state = 'INCLUDE'
    # a soft spot whose cone fades out about 4.5 units from the centre, so the contact
    # shadow dies away well before the frame edge (no hard cut where the image ends)
    sb = bpy.data.lights.new('ShadowSpot', 'SPOT')
    sb.energy = SHADOW_SPOT_W
    sb.shadow_soft_size = 1.5
    sb.spot_size = math.radians(78)
    sb.spot_blend = 1.0
    sbo = bpy.data.objects.new('ShadowSpot', sb)
    bpy.context.scene.collection.objects.link(sbo)
    sbo.location = (0.0, -0.2, 3.6)
    sbo.visible_camera = False
    sbo.visible_glossy = False
    sbo.light_linking.receiver_collection = only_floor
    L['shadowbox'] = sbo
    # (a sun lamp would be simpler, but Cycles ignores light linking on sun lamps)
    lift = area_light('FloorLift', (0.0, 0.0, 7.0), (0.0, 0.0, FLOOR_Z), 24.0, 24.0, FLOOR_LIFT, (1, 1, 1),
                      spread=180, glossy=False)
    lift.data.use_shadow = False
    # without MIS the catcher only light-samples it, so the object never occludes it
    lift.data.cycles.use_multiple_importance_sampling = False
    lift.light_linking.receiver_collection = only_floor
    L['floorlift'] = lift
    return L


def build_world(variant):
    w = bpy.data.worlds.new('Studio')
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    N, L = nt.nodes, nt.links
    out = N.new('ShaderNodeOutputWorld')
    bg = N.new('ShaderNodeBackground')
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])
    ramp_n = N.new('ShaderNodeValToRGB')
    # vertical gradient of a dark studio: floor darkest, ceiling a little lifted
    cr = ramp_n.color_ramp
    cr.elements[0].position = 0.35
    cr.elements[0].color = (0.004, 0.005, 0.007, 1)
    cr.elements[1].position = 0.85
    cr.elements[1].color = (0.030, 0.034, 0.042, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1.0
    mr.inputs['From Max'].default_value = 1.0
    # Generated coords of the world are the view direction
    L.new(sep.outputs['Z'], mr.inputs['Value'])
    L.new(mr.outputs['Result'], ramp_n.inputs['Fac'])
    L.new(ramp_n.outputs['Color'], bg.inputs['Color'])
    # the studio only shows up in reflections on the clear parts; it lights nothing
    # diffusely, so it can neither flatten the model nor leave noise in the shadow catcher
    lp = N.new('ShaderNodeLightPath')
    L.new(lp.outputs['Is Glossy Ray'], bg.inputs['Strength'])
    L.new(bg.outputs['Background'], out.inputs['Surface'])


# ---------------------------------------------------------------- build
def import_model(glb):
    bpy.ops.import_scene.gltf(filepath=glb)
    return {o.name: o for o in bpy.context.scene.objects if o.type == 'MESH'}


def build(variant='dark', glb=DEFAULT_GLB, fibre_subdiv=1):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    objs = import_model(glb)
    label_img = bpy.data.images.get('qflow-label')

    # --- hierarchy: Root (axis to +X) > Roll (ports down-front) > groups
    root_roll = -PORT_ELEVATION        # see roll_for(): ports at -90 deg need roll = -elevation
    root = new_empty('QflowRoot')
    root.rotation_mode = 'XYZ'
    root.rotation_euler = (0.0, math.radians(90.0), 0.0)
    roll = new_empty('QflowRoll', root)
    roll.rotation_mode = 'XYZ'
    roll.rotation_euler = (0.0, 0.0, math.radians(root_roll))
    cap_pos = new_empty('CapAssembly+Z', roll)      # detailed fibre end, world +X
    cap_neg = new_empty('CapAssembly-Z', roll)      # world -X
    housing_grp = new_empty('HousingGroup', roll)
    housing_grp.rotation_mode = 'XYZ'
    housing_grp.rotation_euler = (0, 0, math.radians(roll_for(WINDOW_FEATURE_ANGLE, WINDOW_ELEVATION, root_roll)))
    sleeve_grp = new_empty('SleeveGroup', roll)
    sleeve_grp.rotation_mode = 'XYZ'
    sleeve_grp.rotation_euler = (0, 0, math.radians(roll_for(FEATURE_FRONT_ANGLE, LABEL_ELEVATION, root_roll)))
    bpy.context.view_layer.update()

    # --- materials
    M = {
        'housing': mat_glass('Housing PC', tint=(0.955, 0.972, 0.982), rough=0.035, ior=1.585, shadow=0.94),
        'panel': mat_glass('Housing window panel', tint=(0.955, 0.972, 0.982), rough=0.035, ior=1.585, shadow=0.94, wipe='panel'),
        'cutface': mat_glass('Housing cut face', tint=(0.93, 0.95, 0.965), rough=0.12, ior=1.585, shadow=0.94, wipe='cutface'),
        'cap': mat_glass('End cap clear', tint=(0.95, 0.965, 0.975), rough=0.06, ior=1.49, shadow=0.9),
        'cap_frost': mat_glass('End cap frosted', tint=(0.93, 0.945, 0.955), rough=0.2, ior=1.49, shadow=0.8),
        'seam': mat_glass('Molding seam', tint=(0.92, 0.94, 0.955), rough=0.14, ior=1.49, shadow=0.8),
        'fibre_a': mat_solid('Fibre mPES A', (0.80, 0.795, 0.765), rough=0.55, sheen=0.25, translucent=0.12, spec=0.4),
        'fibre_b': mat_solid('Fibre mPES B', (0.84, 0.835, 0.805), rough=0.55, sheen=0.25, translucent=0.12, spec=0.4),
        'fibre_c': mat_solid('Fibre mPES C', (0.77, 0.765, 0.735), rough=0.55, sheen=0.25, translucent=0.12, spec=0.4),
        'lumen': mat_solid('Fibre lumen', (0.05, 0.047, 0.043), rough=0.8, spec=0.2),
        'potting': mat_solid('Epoxy potting', (0.13, 0.058, 0.013), rough=0.32, coat=0.3, spec=0.5, bump=0.035),
        'oring': mat_solid('Silicone seal', (0.06, 0.062, 0.068), rough=0.45, spec=0.4),
        'label': mat_label(label_img),
    }

    # --- sort GLB objects
    for name, ob in objs.items():
        if name.startswith('HousingFull'):
            ob.hide_render = True
            ob.hide_viewport = True
            parent_keep(ob, housing_grp)
            continue
        if name.startswith('HousingCutaway'):
            weld_and_smooth(ob)
            # faces on the window edges get their own material so the wipe can reveal them
            me = ob.data
            set_material(ob, M['housing'])
            me.materials.append(M['cutface'])
            for p in me.polygons:
                c = p.center
                radial = Vector((c.x, c.y, 0)).normalized()
                if abs(p.normal.dot(radial)) < 0.35 and abs(p.normal.z) < 0.35:
                    p.material_index = 1
            parent_keep(ob, housing_grp)
            continue
        if name.startswith('IdentificationSleeve'):
            weld_and_smooth(ob, angle=60)
            set_material(ob, M['label'])
            parent_keep(ob, sleeve_grp)
            continue
        if name.startswith('mPES fibers'):
            me = ob.data
            bm = bmesh.new()
            bm.from_mesh(me)
            bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
            bm.faces.ensure_lookup_table()
            bm.verts.ensure_lookup_table()
            lumen_holes = scale_lumens(bm, 3, LUMEN_SCALE)
            bmesh.ops.join_triangles(bm, faces=bm.faces, angle_face_threshold=math.radians(10),
                                     angle_shape_threshold=math.radians(80))
            bm.to_mesh(me)
            bm.free()
            if me.has_custom_normals:
                with bpy.context.temp_override(object=ob, active_object=ob, selected_objects=[ob]):
                    bpy.ops.mesh.customdata_custom_splitnormals_clear()
            for p in me.polygons:
                p.use_smooth = True
            me.set_sharp_from_angle(angle=math.radians(70))
            # replace slot by slot: clearing the slot list would reset every face to slot 0
            mats = [M['fibre_a'], M['fibre_b'], M['fibre_c'], M['lumen']]
            for i, m in enumerate(mats):
                me.materials[i] = m
            if fibre_subdiv:
                sd = ob.modifiers.new('Subdiv', 'SUBSURF')
                sd.levels = fibre_subdiv
                sd.render_levels = fibre_subdiv
                sd.boundary_smooth = 'PRESERVE_CORNERS'
            parent_keep(ob, roll)
            continue
        if name.startswith('Potting face'):
            weld_and_smooth(ob)
            set_material(ob, M['potting'])
            parent_keep(ob, roll)
            continue
        if name.startswith('Dark seal seam'):
            weld_and_smooth(ob)
            set_material(ob, M['oring'])
            parent_keep(ob, roll)
            continue
        if name.startswith(CAP_PREFIXES):
            weld_and_smooth(ob)
            if name.startswith(('Axial connector grip', 'Side connector lip', 'Axial port lip')):
                set_material(ob, M['cap_frost'])
            elif name.startswith('Molding seam'):
                set_material(ob, M['seam'])
            elif name.startswith('Clear shoulder'):
                set_material(ob, M['cap'])
            else:
                set_material(ob, M['cap'])
            if not name.startswith('Molding seam'):
                add_bevel(ob, width=0.006, segments=2)
            # GLB-space z decides the side (object origins sit on their part)
            z_glb = ob.location.z
            parent_keep(ob, cap_pos if z_glb > 0 else cap_neg)
            continue
        print('unsorted object', name)

    # window panel (complement of the cut-away) in housing space
    panel = make_window_panel('HousingWindowPanel')
    set_material(panel, M['panel'])
    panel.parent = housing_grp
    # closed end walls for both caps
    for sign, grp in ((1, cap_pos), (-1, cap_neg)):
        cf = make_cap_face('CapEndWall%+d' % sign, sign)
        set_material(cf, M['cap'])
        parent_keep(cf, grp)

    for sign in (1, -1):
        pd = make_potting_disc('PottingResin%+d' % sign, sign)
        set_material(pd, M['potting'])
        if sign > 0:
            drill_holes(pd, lumen_holes, M['lumen'])
        parent_keep(pd, roll)

    # shadow catcher
    bpy.ops.mesh.primitive_plane_add(size=400, location=(0, 0, FLOOR_Z))
    floor = bpy.context.active_object
    floor.name = 'ShadowCatcher'
    floor.is_shadow_catcher = True
    # the catcher is lit only by its own two lights; keep it out of every secondary ray so
    # that light never bounces back onto the module
    floor.visible_glossy = False
    floor.visible_diffuse = False
    floor.visible_transmission = False
    floor.visible_volume_scatter = False
    # purely diffuse: a specular floor would mirror the module into the catcher as faint smudges
    fm = bpy.data.materials.new('Floor')
    fnt, fN, fL = _nodes(fm)
    fd = fN.new('ShaderNodeBsdfDiffuse')
    fd.inputs['Color'].default_value = (0.5, 0.5, 0.5, 1)
    fL.new(fd.outputs[0], fN.new('ShaderNodeOutputMaterial').inputs['Surface'])
    floor.data.materials.append(fm)

    lights = build_lights(variant, floor)
    build_world(variant)

    # camera
    cam_data = bpy.data.cameras.new('Cam')
    cam_data.sensor_fit = 'HORIZONTAL'
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.05
    cam_data.clip_end = 200
    cam = bpy.data.objects.new('Cam', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    setup_render(scene, variant)
    bpy.context.view_layer.update()
    animate(scene, dict(root=root, roll=roll, cap_pos=cap_pos, cap_neg=cap_neg, sleeve=sleeve_grp,
                        housing=housing_grp, cam=cam, mats=M, lights=lights))
    return scene


def setup_render(scene, variant, samples=48, res=(1600, 1200)):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.015
    c.use_denoising = True
    c.denoiser = 'OPENIMAGEDENOISE'
    c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.denoising_prefilter = 'ACCURATE'
    c.max_bounces = 12
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transmission_bounces = 10
    c.transparent_max_bounces = 16
    c.volume_bounces = 0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 0.6
    c.sample_clamp_direct = 0.0
    c.sample_clamp_indirect = 3.0
    c.seed = 7
    c.use_animated_seed = False
    c.film_transparent_glass = True
    c.film_transparent_roughness = 0.35
    c.pixel_filter_type = 'BLACKMAN_HARRIS'
    c.filter_width = 1.6
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.image_settings.compression = 40
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = 0.15
    scene.render.threads_mode = 'AUTO'
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END


# ---------------------------------------------------------------- animation
# Camera keys: (frame, target xyz, azimuth deg, elevation deg, distance, lens mm, fit margin)
# azimuth 0 = straight front (-Y); positive = camera swings to +X (the detailed end).
# distance None = solved so the visible model just fits inside [margin, 1 - margin] of the
# frame (target re-centred on the model); otherwise the target/distance are used as given.
# Each key is reached by an eased move over (move_from, move_to); the camera holds between moves.
CAM_KEYS_SPEC = [
    # (move_from, move_to), target, az, el, dist, lens, fit margin
    ((0, 0),   (0.0, 0.0, 0.0),   -34.0, 21.0, None, 48.0, 0.125),
    ((0, 14),  (0.0, 0.0, 0.0),     0.0,  5.0, None, 58.0, 0.11),
    ((16, 31), (0.0, 0.0, 0.0),    13.0, 12.0, None, 55.0, 0.11),
    ((39, 57), (0.0, 0.0, 0.0),    31.0, 17.0, None, 52.0, 0.11),
    ((59, 75), (2.50, 0.0, 0.0),   70.0, 22.0, 3.55, 70.0, None),
    ((76, 86), (0.0, 0.0, 0.0),    23.0, 19.0, None, 50.0, 0.115),
]
CAM_KEYS = []   # resolved by animate(): ((move_from, move_to), target, az, el, dist, lens)


def cam_state(f):
    keys = CAM_KEYS
    if f <= keys[0][0][1]:
        k = keys[0]
        return k[1], k[2], k[3], k[4], k[5]
    for a, b in zip(keys, keys[1:]):
        if a[0][1] <= f <= b[0][1]:
            t = ramp(f, b[0][0], b[0][1])
            tgt = tuple(lerp(x, y, t) for x, y in zip(a[1], b[1]))
            az = lerp(a[2], b[2], t)
            el = lerp(a[3], b[3], t)
            dist = math.exp(lerp(math.log(a[4]), math.log(b[4]), t))
            lens = lerp(a[5], b[5], t)
            return tgt, az, el, dist, lens
    k = keys[-1]
    return k[1], k[2], k[3], k[4], k[5]


def cam_matrix(tgt, az, el, dist):
    az_r, el_r = math.radians(az), math.radians(el)
    d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
    loc = Vector(tgt) + d * dist
    rot = (-d).to_track_quat('-Z', 'Y')
    return loc, rot


CAP_CLEARANCE = 1.45      # extra travel of the +Z cap so the close-up has a clear view


def part_state(f):
    s = {}
    s['explode'] = EXPLODE * ramp(f, 18, 31)
    s['explode_pos_extra'] = CAP_CLEARANCE * (ramp(f, 59, 68) - ramp(f, 76, 82))
    s['sleeve_z'] = -SLEEVE_SLIDE * ramp(f, 21, 35)
    s['sleeve_fade'] = ramp(f, 26, 35)
    # wipe travels along GLB +Z (world left to right) between frames 39 and 53
    s['wipe'] = lerp(-2.95, 2.95, ramp(f, 39, 53))
    # the floor shadow fades out while the camera is in the close-up (it would fill the frame)
    s['floor_lift'] = FLOOR_LIFT * (1.0 + 60.0 * (ramp(f, 59, 67) - ramp(f, 77, 85)))
    # a soft key that only comes up for the close-up of the potting face
    s['end_key'] = END_KEY * (ramp(f, 59, 69) - ramp(f, 76, 84))
    return s


def fit_camera(scene, cam, f, tgt, az, el, lens, margin):
    """Solve target and distance so the projected model fills [margin, 1-margin]."""
    from bpy_extras.object_utils import world_to_camera_view
    scene.frame_set(f)
    pts = visible_points(scene)
    tgt = Vector(tgt)
    dist = 15.0
    cam.data.lens = lens
    aspect = scene.render.resolution_y / scene.render.resolution_x
    for _ in range(14):
        loc, rot = cam_matrix(tgt, az, el, dist)
        cam.location = loc
        cam.rotation_quaternion = rot
        bpy.context.view_layer.update()
        xs, ys = [], []
        for p in pts:
            v = world_to_camera_view(scene, cam, p)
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


def animate(scene, R):
    cam = R['cam']
    cam.rotation_mode = 'QUATERNION'
    M = R['mats']
    wipe_nodes = [M['panel'].node_tree.nodes['CTRL_wipe'], M['cutface'].node_tree.nodes['CTRL_wipe']]
    fade_node = M['label'].node_tree.nodes['CTRL_fade']
    # parts first, so the camera fit can see where they are
    for f in range(FRAME_START, FRAME_END + 1):
        s = part_state(f)
        R['cap_pos'].location = (0, 0, s['explode'] + s['explode_pos_extra'])
        R['cap_neg'].location = (0, 0, -s['explode'])
        R['cap_pos'].keyframe_insert('location', frame=f)
        R['cap_neg'].keyframe_insert('location', frame=f)
        R['sleeve'].location = (0, 0, s['sleeve_z'])
        R['sleeve'].keyframe_insert('location', frame=f)
        for n in wipe_nodes:
            n.outputs[0].default_value = s['wipe']
            n.outputs[0].keyframe_insert('default_value', frame=f)
        fade_node.outputs[0].default_value = s['sleeve_fade']
        fade_node.outputs[0].keyframe_insert('default_value', frame=f)
        lift = R['lights']['floorlift'].data
        lift.energy = s['floor_lift']
        lift.keyframe_insert('energy', frame=f)
        ek = R['lights']['endkey'].data
        ek.energy = s['end_key']
        ek.keyframe_insert('energy', frame=f)
    _linearize([R['cap_pos'], R['cap_neg'], R['sleeve'], R['lights']['floorlift'].data,
                R['lights']['endkey'].data,
                M['panel'].node_tree, M['cutface'].node_tree, M['label'].node_tree])
    CAM_KEYS.clear()
    for (mv, tgt, az, el, dist, lens, margin) in CAM_KEYS_SPEC:
        if dist is None:
            tgt, dist = fit_camera(scene, cam, mv[1], tgt, az, el, lens, margin)
        CAM_KEYS.append((mv, tgt, az, el, dist, lens))
    for f in range(FRAME_START, FRAME_END + 1):
        tgt, az, el, dist, lens = cam_state(f)
        loc, rot = cam_matrix(tgt, az, el, dist)
        cam.location = loc
        cam.rotation_quaternion = rot
        cam.data.lens = lens
        cam.keyframe_insert('location', frame=f)
        cam.keyframe_insert('rotation_quaternion', frame=f)
        cam.data.keyframe_insert('lens', frame=f)
    _linearize([cam, cam.data])
    scene.frame_set(FRAME_START)


def _linearize(idbs):
    for idb in idbs:
        ad = idb.animation_data
        if ad and ad.action:
            for fc in _fcurves(ad):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'LINEAR'


def _fcurves(ad):
    act = ad.action
    if hasattr(act, 'fcurves'):
        try:
            return list(act.fcurves)
        except Exception:
            pass
    out = []
    # layered actions (Blender 4.4+)
    for layer in getattr(act, 'layers', []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                out.extend(cb.fcurves)
    return out


# ---------------------------------------------------------------- framing check
def visible_points(scene, stride=1):
    """World-space vertices of everything that renders (skips faded parts)."""
    dg = bpy.context.evaluated_depsgraph_get()
    pts = []
    fade = bpy.data.materials['Label sleeve (printed)'].node_tree.nodes['CTRL_fade'].outputs[0].default_value
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.hide_render or ob.is_shadow_catcher:
            continue
        if ob.name.startswith('IdentificationSleeve') and fade > 0.98:
            continue
        if ob.name.startswith('HousingWindowPanel'):
            continue   # covered by the cut-away bounds
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        vs = me.vertices
        step = stride if len(vs) < 4000 else max(stride, len(vs) // 3000)
        for i in range(0, len(vs), step):
            pts.append(mw @ vs[i].co)
        ev.to_mesh_clear()
    return pts


def framing_report(scene, frames=None):
    from bpy_extras.object_utils import world_to_camera_view
    rows = []
    frames = frames if frames is not None else range(FRAME_START, FRAME_END + 1)
    for f in frames:
        scene.frame_set(f)
        pts = visible_points(scene)
        cam = scene.camera
        xs, ys = [], []
        for p in pts:
            v = world_to_camera_view(scene, cam, p)
            if v.z > 0:
                xs.append(v.x)
                ys.append(v.y)
        rows.append((f, min(xs), max(xs), min(ys), max(ys)))
    return rows


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--glb', default=DEFAULT_GLB)
    ap.add_argument('--save', default=os.path.join(HERE, 'qflow_seq.blend'))
    ap.add_argument('--check-framing', action='store_true')
    a = ap.parse_args(argv)
    scene = build('dark', a.glb)
    if a.check_framing:
        for f, x0, x1, y0, y1 in framing_report(scene):
            flag = '' if (x0 >= 0.1 and x1 <= 0.9 and y0 >= 0.1 and y1 <= 0.9) else '  <-- outside 80% safe area'
            print('frame %3d  x %.3f..%.3f  y %.3f..%.3f%s' % (f, x0, x1, y0, y1, flag))
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=a.save)
        print('saved', a.save)


if __name__ == '__main__':
    main(sys.argv[1:])
