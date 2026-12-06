"""Shot 'module' - stages 6, 7 and the wide parts of 8, built from the owner's Qflow GLB.

Stage 6 (potting): the bare fibre bundle; resin forms at both ends (translucent amber, cures to an
  opaque warm cream), then the camera faces the cut end with its open lumens.
Stage 7 (module): the clear housing slides over the bundle, the end caps close in, the label band
  slides on; a slow hero turn; then the label fades and a window opens in the housing.
Stage 8 (wide): flows. Violet feed streams into the left axial port, violet pulses travel along the
  fibres (inside the lumens), deep-violet retentate leaves the right axial port, cyan permeate
  drifts out of the bundle into the shell space and leaves through the side ports.

Geometry code adapted from ../blender/scene.py (copied). GLB long axis Z -> world X.
"""
import math

import bpy
import bmesh
from mathutils import Matrix, Vector

from lib import common as C

PORT_ELEVATION = -58.0
LABEL_ELEVATION = 10.0
WINDOW_ELEVATION = 72.0
WINDOW_FEATURE_ANGLE = -67.0
FEATURE_FRONT_ANGLE = -90.0
FLOOR_Z = -1.02
SHADOW_SPOT_W = 2600.0
FLOOR_LIFT = 3500.0
LUMEN_SCALE = 1.22   # GLB lumen/OD ~0.49 -> brochure 300/500 um = 0.6
CAP_PREFIXES = ('Molded end cap', 'Molded cap rim', 'Clear shoulder', 'Molding seam',
                'Axial connector neck', 'Axial connector grip', 'Axial port lip',
                'Side-use connector', 'Side connector lip')

# ---- timeline (global frames)
F_S6 = 104          # bundle alone
F_POT = (106, 113)  # resin forms
F_CURE = (111, 118)
F_END_CU = (110, 120)   # camera to the end face
F_HOUSING = (122, 132)
F_CAPS = (127, 137)
F_SLEEVE = (130, 138)
F_LABEL_OUT = (140, 146)
F_WINDOW = (141, 150)
F_FLOW = (146, 152)


def roll_for(feature_angle, elevation, root_roll):
    return (-90.0 - elevation - feature_angle) - root_roll


def parent_keep(child, parent):
    mw = child.matrix_world.copy() if child.parent is None else child.matrix_basis.copy()
    child.parent = parent
    child.matrix_parent_inverse = Matrix.Identity(4)
    child.matrix_basis = mw


def weld_and_smooth(obj, angle=35.0):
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
    return m


def mat_glass_wipe(name, tint, rough, ior, shadow, wipe):
    """Clear housing with a soft wipe band along object Z (CTRL_wipe) and a global fade (CTRL_alpha)."""
    mat = C.mat_glass(name, tint=tint, rough=rough, ior=ior, shadow=shadow)
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = [n for n in N if n.type == 'OUTPUT_MATERIAL'][0]
    src = out.inputs['Surface'].links[0].from_socket
    if wipe:
        tc = N.new('ShaderNodeTexCoord')
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        ctrl = C.control_value(nt, 'CTRL_wipe', -4.0)
        w = 0.22
        lo = N.new('ShaderNodeMath'); lo.operation = 'SUBTRACT'; lo.inputs[1].default_value = w
        hi = N.new('ShaderNodeMath'); hi.operation = 'ADD'; hi.inputs[1].default_value = w
        L.new(ctrl.outputs[0], lo.inputs[0]); L.new(ctrl.outputs[0], hi.inputs[0])
        mr = N.new('ShaderNodeMapRange')
        mr.interpolation_type = 'SMOOTHSTEP'
        L.new(sep.outputs['Z'], mr.inputs['Value'])
        L.new(lo.outputs[0], mr.inputs['From Min'])
        L.new(hi.outputs[0], mr.inputs['From Max'])
        if wipe == 'panel':
            mr.inputs['To Min'].default_value = 1.0
            mr.inputs['To Max'].default_value = 0.0
        else:
            mr.inputs['To Min'].default_value = 0.0
            mr.inputs['To Max'].default_value = 1.0
        tr2 = N.new('ShaderNodeBsdfTransparent')
        m2 = N.new('ShaderNodeMixShader')
        L.new(mr.outputs['Result'], m2.inputs['Fac'])
        L.new(src, m2.inputs[1])
        L.new(tr2.outputs['BSDF'], m2.inputs[2])
        L.new(m2.outputs[0], out.inputs['Surface'])
    C.add_fade(mat, 1.0)
    return mat


def mat_label(image):
    mat = bpy.data.materials.new('Label sleeve (printed)')
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    tex = N.new('ShaderNodeTexImage')
    tex.image = image
    tex.interpolation = 'Cubic'
    uv = N.new('ShaderNodeUVMap')
    L.new(uv.outputs['UV'], tex.inputs['Vector'])
    cc = N.new('ShaderNodeHueSaturation')
    cc.inputs['Value'].default_value = 0.93
    L.new(tex.outputs['Color'], cc.inputs['Color'])
    L.new(cc.outputs['Color'], p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.58
    p.inputs['Specular IOR Level'].default_value = 0.35
    p.inputs['Sheen Weight'].default_value = 0.15
    L.new(p.outputs[0], out.inputs['Surface'])
    C.add_fade(mat, 1.0)
    return mat


def mat_fibre(name, color):
    """mPES fibre: matte off-white with sheen; violet flow pulses travel along world X (CTRL_flow, CTRL_t)."""
    mat = bpy.data.materials.new(name)
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Roughness'].default_value = 0.55
    p.inputs['Sheen Weight'].default_value = 0.25
    p.inputs['Specular IOR Level'].default_value = 0.4
    tl = N.new('ShaderNodeBsdfTranslucent')
    tl.inputs['Color'].default_value = (*color, 1)
    mx = N.new('ShaderNodeMixShader')
    mx.inputs['Fac'].default_value = 0.12
    L.new(p.outputs[0], mx.inputs[1])
    L.new(tl.outputs[0], mx.inputs[2])
    # pulses: s = x*k - t + noise(y,z)*j ; band = smoothstep peak of fract(s)
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])      # object space: GLB Z is the fibre axis
    nz = N.new('ShaderNodeTexWhiteNoise')
    nz.noise_dimensions = '3D'
    snap = N.new('ShaderNodeVectorMath'); snap.operation = 'SNAP'
    snap.inputs[1].default_value = (0.045, 0.045, 1000.0)
    cmb = N.new('ShaderNodeCombineXYZ')
    L.new(sep.outputs['X'], cmb.inputs['X'])
    L.new(sep.outputs['Y'], cmb.inputs['Y'])
    L.new(cmb.outputs[0], snap.inputs[0])
    L.new(snap.outputs[0], nz.inputs['Vector'])
    t = C.control_value(nt, 'CTRL_t', 0.0)
    fl = C.control_value(nt, 'CTRL_flow', 0.0)

    def m(op, a, b):
        n = N.new('ShaderNodeMath')
        n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n.outputs[0]
    s = m('ADD', m('SUBTRACT', m('MULTIPLY', sep.outputs['Z'], 0.32), m('MULTIPLY', t.outputs[0], m('ADD', 0.8, m('MULTIPLY', nz.outputs['Value'], 0.5)))), m('MULTIPLY', nz.outputs['Value'], 17.0))
    fr = m('FRACT', s, 0.0)
    band = N.new('ShaderNodeMapRange')
    band.interpolation_type = 'SMOOTHSTEP'
    band.inputs['From Min'].default_value = 0.74
    band.inputs['From Max'].default_value = 0.985
    L.new(fr, band.inputs['Value'])
    # colour drifts from feed violet (inlet, -Z) to deep retentate violet (+Z)
    cr = N.new('ShaderNodeMapRange')
    L.new(sep.outputs['Z'], cr.inputs['Value'])
    cr.inputs['From Min'].default_value = -2.5
    cr.inputs['From Max'].default_value = 2.5
    mixc = N.new('ShaderNodeMix'); mixc.data_type = 'RGBA'
    L.new(cr.outputs[0], mixc.inputs['Factor'])
    mixc.inputs['A'].default_value = (0.42, 0.26, 1.0, 1)
    mixc.inputs['B'].default_value = (0.20, 0.06, 0.75, 1)
    em = N.new('ShaderNodeEmission')
    L.new(mixc.outputs['Result'], em.inputs['Color'])
    L.new(m('MULTIPLY', m('MULTIPLY', band.outputs['Result'], fl.outputs[0]), 12.0), em.inputs['Strength'])
    add = N.new('ShaderNodeAddShader')
    L.new(mx.outputs[0], add.inputs[0])
    L.new(em.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return mat


def mat_resin():
    """Potting resin: liquid translucent amber (CTRL_cure 0) -> cured opaque warm cream (1)."""
    mat = bpy.data.materials.new('Potting resin')
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    liq = N.new('ShaderNodeBsdfPrincipled')
    liq.inputs['Base Color'].default_value = (0.95, 0.62, 0.22, 1)
    liq.inputs['Roughness'].default_value = 0.08
    liq.inputs['Transmission Weight'].default_value = 0.85
    liq.inputs['IOR'].default_value = 1.5
    cur = N.new('ShaderNodeBsdfPrincipled')
    cur.inputs['Base Color'].default_value = (0.80, 0.68, 0.44, 1)
    cur.inputs['Roughness'].default_value = 0.35
    cur.inputs['Coat Weight'].default_value = 0.3
    cur.inputs['Subsurface Weight'].default_value = 0.3
    cur.inputs['Subsurface Radius'].default_value = (0.5, 0.3, 0.15)
    cur.inputs['Subsurface Scale'].default_value = 0.02
    k = C.control_value(nt, 'CTRL_cure', 1.0)
    mx = N.new('ShaderNodeMixShader')
    L.new(k.outputs[0], mx.inputs['Fac'])
    L.new(liq.outputs[0], mx.inputs[1])
    L.new(cur.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    C.add_fade(mat, 1.0)
    return mat


def make_window_panel(name, coll, a0=-152.0, a1=18.0, r_in=0.5, r_out=0.53, z0=-2.465, z1=2.465, step=4.14):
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
        bm.faces.new((o0[i], o0[i + 1], o1[i + 1], o1[i]))
        bm.faces.new((i0[i + 1], i0[i], i1[i], i1[i + 1]))
        bm.faces.new((o0[i + 1], o0[i], i0[i], i0[i + 1]))
        bm.faces.new((o1[i], o1[i + 1], i1[i + 1], i1[i]))
    bm.faces.new((o0[0], o1[0], i1[0], i0[0]))
    bm.faces.new((o1[n], o0[n], i0[n], i1[n]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return C.mesh_object(name, bm, coll, sharp_angle=35)


def make_cap_face(name, coll, sign, n=128):
    r_in, r_out = 0.17, 0.475
    z_in, z_out = 2.665, 2.605
    t = 0.035
    prof = [(r_in, z_in), (r_out, z_out), (r_out, z_out - t), (r_in, z_in - t)]
    bm = bmesh.new()
    rings = []
    for (r, z) in prof:
        rings.append([bm.verts.new((r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n), sign * z))
                      for i in range(n)])
    for k in range(4):
        A, B = rings[k], rings[(k + 1) % 4]
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((A[i], A[j], B[j], B[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return C.mesh_object(name, bm, coll, sharp_angle=35)


def make_potting_disc(name, coll, sign, r=0.497, z_in=2.27, z_out=2.50, n=128):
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
    ob = C.mesh_object(name, bm, coll, smooth=False)
    for p in ob.data.polygons:
        p.use_smooth = len(p.vertices) == 4
    ob.data.set_sharp_from_angle(angle=math.radians(35))
    return ob


def scale_lumens(bm, mat_index, k):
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


def drill_holes(disc, holes, mat, coll, sign, z_bottom=2.30, z_top=2.62, seg=16):
    bm = bmesh.new()
    zc = sign * (z_top + z_bottom) / 2
    for (cx, cy, r) in holes:
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r * 0.96,
                              radius2=r * 0.96, depth=z_top - z_bottom, matrix=Matrix.Translation((cx, cy, zc)))
    me = bpy.data.meshes.new('LumenCutter')
    bm.to_mesh(me)
    bm.free()
    me.materials.append(mat)
    cutter = bpy.data.objects.new('LumenCutter', me)
    coll.objects.link(cutter)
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


def build_lights(coll, floor):
    k = 1.0
    warm = C.WARM
    no_floor = bpy.data.collections.new('ModNotFloor')
    no_floor.objects.link(floor)
    no_floor.collection_objects[0].light_linking.link_state = 'EXCLUDE'
    L = {}
    L['key'] = C.area_light('M_Key', coll, (-2.6, -4.2, 4.6), (0.2, 0, -0.2), 5.0, 3.0, 1450 * k, warm, spread=120)
    L['top'] = C.area_light('M_TopStrip', coll, (0.0, -1.4, 4.4), (0.0, 0.0, 0.0), 10.0, 0.7, 520 * k, (1.0, 0.99, 0.98), spread=90)
    L['fill'] = C.area_light('M_Fill', coll, (2.5, -6.5, -0.4), (0, 0, 0), 6.0, 2.5, 260 * k, (0.92, 0.96, 1.0), spread=150)
    L['cyan'] = C.area_light('M_RimCyan', coll, (-6.5, 4.2, 1.6), (-0.6, 0, 0), 1.2, 5.0, 520 * k, C.ACCENT_CYAN, spread=60)
    L['violet'] = C.area_light('M_RimViolet', coll, (6.5, 4.2, 1.8), (0.6, 0, 0), 1.2, 5.0, 520 * k, C.ACCENT_VIOLET, spread=60)
    L['edge_top'] = C.area_light('M_EdgeTopCyan', coll, (0.0, 5.2, 2.7), (0, 0, 0), 11.0, 0.45, 300 * k, C.ACCENT_CYAN, spread=70)
    L['edge_low'] = C.area_light('M_EdgeLowViolet', coll, (0.0, 5.2, -0.75), (0, 0, 0), 11.0, 0.45, 260 * k, C.ACCENT_VIOLET, spread=70)
    L['back'] = C.area_light('M_Back', coll, (0.0, 5.5, 4.6), (0, 0, 0), 9.0, 1.2, 300 * k, (0.96, 0.98, 1.0), spread=90)
    L['endkey'] = C.area_light('M_EndKey', coll, (7.2, -3.4, 3.6), (2.5, 0.0, 0.0), 3.0, 3.0, 0.0, (1.0, 0.975, 0.95), spread=120)
    for key in L:
        L[key].light_linking.receiver_collection = no_floor
    only_floor = bpy.data.collections.new('ModOnlyFloor')
    only_floor.objects.link(floor)
    only_floor.collection_objects[0].light_linking.link_state = 'INCLUDE'
    sb = bpy.data.lights.new('M_ShadowSpot', 'SPOT')
    sb.energy = SHADOW_SPOT_W
    sb.shadow_soft_size = 1.5
    sb.spot_size = math.radians(78)
    sb.spot_blend = 1.0
    sbo = bpy.data.objects.new('M_ShadowSpot', sb)
    coll.objects.link(sbo)
    sbo.location = (0.0, -0.2, 3.6)
    sbo.visible_camera = False
    sbo.visible_glossy = False
    sbo.light_linking.receiver_collection = only_floor
    lift = C.area_light('M_FloorLift', coll, (0.0, 0.0, 7.0), (0.0, 0.0, FLOOR_Z), 24.0, 24.0, FLOOR_LIFT, (1, 1, 1),
                        spread=180, glossy=False)
    lift.data.use_shadow = False
    lift.data.cycles.use_multiple_importance_sampling = False
    lift.light_linking.receiver_collection = only_floor
    L['floorlift'] = lift
    return L


class ModuleShot(C.Shot):
    exposure = 0.15

    def __init__(self, coll, glb):
        super().__init__(coll)
        bpy.ops.import_scene.gltf(filepath=glb)
        imported = [o for o in bpy.context.selected_objects]
        objs = {}
        for o in imported:
            for c in list(o.users_collection):
                c.objects.unlink(o)
            coll.objects.link(o)
            if o.type == 'MESH':
                objs[o.name] = o
        label_img = bpy.data.images.get('qflow-label')
        root_roll = -PORT_ELEVATION
        root = C.new_empty('QflowRoot', coll)
        root.rotation_mode = 'XYZ'
        root.rotation_euler = (0.0, math.radians(90.0), 0.0)
        roll = C.new_empty('QflowRoll', coll, root)
        roll.rotation_mode = 'XYZ'
        roll.rotation_euler = (0.0, 0.0, math.radians(root_roll))
        cap_pos = C.new_empty('CapAssembly+Z', coll, roll)
        cap_neg = C.new_empty('CapAssembly-Z', coll, roll)
        housing_slide = C.new_empty('HousingSlide', coll, roll)
        housing_grp = C.new_empty('HousingGroup', coll, housing_slide)
        housing_grp.rotation_mode = 'XYZ'
        housing_grp.rotation_euler = (0, 0, math.radians(roll_for(WINDOW_FEATURE_ANGLE, WINDOW_ELEVATION, root_roll)))
        sleeve_grp = C.new_empty('SleeveGroup', coll, roll)
        sleeve_grp.rotation_mode = 'XYZ'
        sleeve_grp.rotation_euler = (0, 0, math.radians(roll_for(FEATURE_FRONT_ANGLE, LABEL_ELEVATION, root_roll)))
        bpy.context.view_layer.update()

        M = {
            'housing': mat_glass_wipe('Housing PC', (0.955, 0.972, 0.982), 0.035, 1.585, 0.94, None),
            'panel': mat_glass_wipe('Housing window panel', (0.955, 0.972, 0.982), 0.035, 1.585, 0.94, 'panel'),
            'cutface': mat_glass_wipe('Housing cut face', (0.93, 0.95, 0.965), 0.12, 1.585, 0.94, 'cutface'),
            'cap': C.add_fade(C.mat_glass('End cap clear', tint=(0.95, 0.965, 0.975), rough=0.06, ior=1.49, shadow=0.9)),
            'cap_frost': C.add_fade(C.mat_glass('End cap frosted', tint=(0.93, 0.945, 0.955), rough=0.2, ior=1.49, shadow=0.8)),
            'seam': C.add_fade(C.mat_glass('Molding seam', tint=(0.92, 0.94, 0.955), rough=0.14, ior=1.49, shadow=0.8)),
            'fibre_a': mat_fibre('Fibre mPES A', (0.80, 0.795, 0.765)),
            'fibre_b': mat_fibre('Fibre mPES B', (0.84, 0.835, 0.805)),
            'fibre_c': mat_fibre('Fibre mPES C', (0.77, 0.765, 0.735)),
            'lumen': C.mat_solid('Fibre lumen', (0.05, 0.047, 0.043), rough=0.8, spec=0.2),
            'resin': mat_resin(),
            'oring': C.add_fade(C.mat_solid('Silicone seal', (0.06, 0.062, 0.068), rough=0.45, spec=0.4)),
            'label': mat_label(label_img),
        }
        self.M = M
        self.caps = []
        self.housing_objs = []
        self.resin_objs = []
        self.port_lips = {}
        for name, ob in objs.items():
            if name.startswith('HousingFull'):
                ob.hide_render = True
                ob.hide_viewport = True
                parent_keep(ob, housing_grp)
                continue
            if name.startswith('HousingCutaway'):
                weld_and_smooth(ob)
                me = ob.data
                C.set_material(ob, M['housing'])
                me.materials.append(M['cutface'])
                for p in me.polygons:
                    c = p.center
                    radial = Vector((c.x, c.y, 0)).normalized()
                    if abs(p.normal.dot(radial)) < 0.35 and abs(p.normal.z) < 0.35:
                        p.material_index = 1
                parent_keep(ob, housing_grp)
                self.housing_objs.append(ob)
                continue
            if name.startswith('IdentificationSleeve'):
                weld_and_smooth(ob, angle=60)
                C.set_material(ob, M['label'])
                parent_keep(ob, sleeve_grp)
                self.sleeve = ob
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
                for i, mm in enumerate([M['fibre_a'], M['fibre_b'], M['fibre_c'], M['lumen']]):
                    me.materials[i] = mm
                sd = ob.modifiers.new('Subdiv', 'SUBSURF')
                sd.levels = 1
                sd.render_levels = 1
                sd.boundary_smooth = 'PRESERVE_CORNERS'
                parent_keep(ob, roll)
                self.fibres = ob
                continue
            if name.startswith('Potting face'):
                weld_and_smooth(ob)
                C.set_material(ob, M['resin'])
                parent_keep(ob, roll)
                self.resin_objs.append(ob)
                continue
            if name.startswith('Dark seal seam'):
                weld_and_smooth(ob)
                C.set_material(ob, M['oring'])
                parent_keep(ob, roll)
                self.caps.append(ob)
                continue
            if name.startswith(CAP_PREFIXES):
                weld_and_smooth(ob)
                if name.startswith(('Axial connector grip', 'Side connector lip', 'Axial port lip')):
                    C.set_material(ob, M['cap_frost'])
                elif name.startswith('Molding seam'):
                    C.set_material(ob, M['seam'])
                else:
                    C.set_material(ob, M['cap'])
                if not name.startswith('Molding seam'):
                    add_bevel(ob)
                z_glb = ob.location.z
                if name.startswith(('Axial port lip', 'Side connector lip')):
                    self.port_lips[(name.split('.')[0], 1 if z_glb > 0 else -1)] = ob
                parent_keep(ob, cap_pos if z_glb > 0 else cap_neg)
                self.caps.append(ob)
                continue
        panel = make_window_panel('HousingWindowPanel', coll)
        C.set_material(panel, M['panel'])
        panel.parent = housing_grp
        self.housing_objs.append(panel)
        for sign, grp in ((1, cap_pos), (-1, cap_neg)):
            cf = make_cap_face('CapEndWall%+d' % sign, coll, sign)
            C.set_material(cf, M['cap'])
            parent_keep(cf, grp)
            self.caps.append(cf)
        for sign in (1, -1):
            pd = make_potting_disc('PottingResin%+d' % sign, coll, sign)
            C.set_material(pd, M['resin'])
            drill_holes(pd, lumen_holes, M['lumen'], coll, sign)
            # pivot at the outer end so the resin can grow inward along the axis
            pd.data.transform(Matrix.Translation((0, 0, -sign * 2.50)))
            pd.location = (0, 0, sign * 2.50)
            parent_keep(pd, roll)
            pd.location = (0, 0, sign * 2.50)
            self.resin_objs.append(pd)
        self.resin_discs = [o for o in self.resin_objs if o.name.startswith('PottingResin')]

        self.floor = C.shadow_floor(coll, FLOOR_Z, size=400, name='M_ShadowCatcher')
        self.lights = build_lights(coll, self.floor)
        self.cam = C.new_camera('M_Cam', coll, 50)
        self.R = dict(root=root, roll=roll, cap_pos=cap_pos, cap_neg=cap_neg, sleeve=sleeve_grp,
                      housing_slide=housing_slide, housing=housing_grp)
        bpy.context.view_layer.update()
        self._flows(coll)
        self._camera_keys()

    # -------------------------------------------------------------- flows (stage 8)
    def _flows(self, coll):
        self.m_perm = C.mat_particle('Permeate', C.C_PERMEATE, strength=3.0)
        cap = C.proto_capsule('M_streak', coll)
        self.pc_perm = C.point_cloud('M_perm', coll, cap, self.m_perm)

        def centre(ob):
            pts = C.bbox_points([ob])
            return sum(pts, Vector()) / len(pts)
        ai = centre(self.port_lips[('Axial port lip', -1)])
        ao = centre(self.port_lips[('Axial port lip', 1)])
        sp = centre(self.port_lips[('Side connector lip', 1)])
        d = Vector((0, sp.y, sp.z)).normalized()
        V = Vector
        self.tubes = []
        mf = C.mat_flow_tube('Feed tubing', C.C_FEED, strength=1.1, fade_start=True)
        ob, _ = C.sweep_tube('M_feed_tube', coll, [ai + V((-0.75, 0.75, -0.95)), ai + V((-0.78, 0.35, -0.55)),
                                                     ai + V((-0.45, 0.0, -0.06)), ai + V((-0.02, 0, 0))], 0.06, mf)
        self.tubes.append((ob, mf))
        mr = C.mat_flow_tube('Retentate tubing', C.C_RETENTATE, strength=1.3, fade_start=False, fade_end=True)
        ob, _ = C.sweep_tube('M_ret_tube', coll, [ao + V((0.02, 0, 0)), ao + V((0.45, 0.0, -0.06)),
                                                    ao + V((0.78, 0.35, -0.55)), ao + V((0.75, 0.75, -0.95))], 0.06, mr)
        self.tubes.append((ob, mr))
        mp = C.mat_flow_tube('Permeate tubing', C.C_PERMEATE, strength=1.0, fade_start=False, fade_end=True)
        p1 = sp + d * 0.28
        pts = [sp - d * 0.02, p1, p1 + V((0.25, -0.25, -0.1)), p1 + V((0.6, -0.75, -0.14))]
        pts = [V((q.x, q.y, max(q.z, FLOOR_Z + 0.07))) for q in pts]
        ob, _ = C.sweep_tube('M_perm_tube', coll, pts, 0.05, mp)
        self.tubes.append((ob, mp))

    def flows(self, f, k):
        """Flow strength k (0..1) at frame f: tubing liquid pulses and permeate glints in the window."""
        for ob, m in self.tubes:
            C.set_ctrl(m, 'CTRL_alpha', k)
            C.set_ctrl(m, 'CTRL_t', f * 0.16)
            ob.hide_render = k <= 0.001
        per, rpe, rot_p, sc_p = [], [], [], []
        if k > 0.001:
            # permeate leaving the bundle surface inside the open window (upper front), drifting outward
            for i in range(0):     # in-window glints read as dust at page size: disabled
                s = (C.hash01(i, 41) + f * 0.035) % 1.0
                x = -2.05 + 4.1 * C.hash01(i, 42)
                ang = math.radians(25 + 100 * C.hash01(i, 43))
                d = Vector((0, -math.cos(ang), math.sin(ang)))
                p = Vector((x, 0, 0)) + d * (0.43 + 0.08 * s)
                env = math.sin(math.pi * s) * k
                per.append(tuple(p)); rpe.append(0.024 * env); rot_p.append(C.streak_rot(d)); sc_p.append((1.6, 1, 1))
        C.set_points(self.pc_perm, per, rpe, rot_p, sc_p)

    # -------------------------------------------------------------- camera
    def _camera_keys(self):
        sc = bpy.context.scene
        pts = C.bbox_points([o for o in self.caps + self.housing_objs + [self.fibres] if o.type == 'MESH'])
        pts_flow = pts + C.bbox_points([o for o, _ in self.tubes])
        cam = self.cam

        def fit(tgt, az, el, lens, margin):
            t, d = C.fit_view(sc, cam, pts, tgt, az, el, lens, margin)
            return (t, az, el, d, lens)

        def fitf(tgt, az, el, lens, margin):
            t, d = C.fit_view(sc, cam, pts_flow, tgt, az, el, lens, margin)
            return (t, az, el, d, lens)
        bundle_pts = C.bbox_points([self.fibres])
        tb, db = C.fit_view(sc, cam, bundle_pts, (0, 0, 0), -30.0, 18.0, 50.0, 0.14)
        self.K = [
            (104, (tb, -30.0, 18.0, db * 1.04, 50.0)),
            (115, (tb, -18.0, 15.0, db, 50.0)),
            (120, ((2.50, 0.0, 0.0), 68.0, 20.0, 3.4, 70.0)),
            (122, ((2.50, 0.0, 0.0), 66.0, 20.0, 3.5, 70.0)),
            (133, fit((0, 0, 0), -34.0, 21.0, 48.0, 0.125)),
            (141, fit((0, 0, 0), -8.0, 10.0, 52.0, 0.11)),
            (150, fitf((0, 0, 0), 22.0, 19.0, 50.0, 0.085)),
            (154, fitf((0, 0, 0), 22.0, 19.0, 50.0, 0.085)),
            (160, ((0.15, -0.25, 0.35), 18.0, 24.0, 2.2, 50.0)),
            (172, fitf((0, 0, 0), 14.0, 17.0, 50.0, 0.10)),
            (177, fitf((0, 0, 0), 20.0, 19.0, 50.0, 0.085)),
        ]

    # -------------------------------------------------------------- per frame
    def apply(self, f):
        R, M = self.R, self.M
        # stage 6: resin
        pot = C.ramp(f, *F_POT)
        for d in self.resin_discs:
            d.scale = (1.0, 1.0, max(0.02, pot))
        C.set_ctrl(M['resin'], 'CTRL_alpha', C.ramp(f, F_POT[0], F_POT[0] + 3))
        C.set_ctrl(M['resin'], 'CTRL_cure', C.ramp(f, *F_CURE))
        for o in self.resin_objs:
            o.hide_render = pot <= 0.0
        # stage 7: housing slides on from the left, caps close in, sleeve slides on
        h = C.ramp(f, *F_HOUSING)
        R['housing_slide'].location = (0, 0, -7.0 * (1 - h))
        ha = C.ramp(f, F_HOUSING[0], F_HOUSING[0] + 5)
        for k in ('housing', 'panel', 'cutface'):
            C.set_ctrl(M[k], 'CTRL_alpha', ha)
        for o in self.housing_objs:
            o.hide_render = ha <= 0.0
        c = C.ramp(f, *F_CAPS)
        R['cap_pos'].location = (0, 0, 1.6 * (1 - c))
        R['cap_neg'].location = (0, 0, -1.6 * (1 - c))
        ca = C.ramp(f, F_CAPS[0] - 1, F_CAPS[0] + 4)
        for k in ('cap', 'cap_frost', 'seam', 'oring'):
            C.set_ctrl(M[k], 'CTRL_alpha', ca)
        for o in self.caps:
            o.hide_render = ca <= 0.0
        s = C.ramp(f, *F_SLEEVE)
        R['sleeve'].location = (0, 0, -3.2 * (1 - s))
        sa = C.ramp(f, F_SLEEVE[0], F_SLEEVE[0] + 4) * (1 - C.ramp(f, *F_LABEL_OUT))
        C.set_ctrl(M['label'], 'CTRL_alpha', sa)
        self.sleeve.hide_render = sa <= 0.0
        # window wipe along GLB +Z
        wipe = C.lerp(-2.95, 2.95, C.ramp(f, *F_WINDOW))
        for k in ('panel', 'cutface'):
            C.set_ctrl(M[k], 'CTRL_wipe', wipe)
        # stage 8: flows
        k = C.ramp(f, *F_FLOW)
        for key in ('fibre_a', 'fibre_b', 'fibre_c'):
            C.set_ctrl(M[key], 'CTRL_flow', k)
            C.set_ctrl(M[key], 'CTRL_t', f * 0.11)
        self.flows(f, k)
        # close-up key and floor lift for the end-face close-up
        cu = C.ramp(f, 110, 118) * (1 - C.ramp(f, 122, 128))
        self.lights['endkey'].data.energy = 160.0 * cu
        self.lights['floorlift'].data.energy = FLOOR_LIFT * (1.0 + 60.0 * cu)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, **kw):
    return ModuleShot(coll, glb)
