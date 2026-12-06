"""Real-time export adapter: presents the Lincotech CORONA scene (scene.py: views + DISSOLVES + apply_frame) with the
shot interface the shared exporter expects (blender-source/tools/rt_export.py: TIMELINE, Scene([shot]), shot.apply(f),
shot.cam, shot.exposure, collection SHOT_<name>). Nothing in scene.py or its modules is changed; this file only reads
them. Used by export_rt.py (and the census / check tools), which register it as the module `scene` before calling
rt_export.run().

Shots = the scene's views in timeline order, one shot per stretch of frames a view is on screen (a view that comes
back later is a second shot: 'cut2', 'ext2'). Each shot's range runs from the first to the last frame of its
dissolves, so plan(f) below is exactly scene.dissolve_at / dissolve_weights (cross: smootherstep; dip: a fades out
before b fades in) and the WebGL player's scene.js uses the same table (bake.json 'timeline' + DISSOLVES there).

Float frames: everything in the scene is a function of the frame number and continuous in it, except
line.cu_exposure(), a Riemann sum in 0.5-frame steps (copper on the packages of tray C, stage 5): for non-integer
frames it is linearly interpolated between the two integer frames here, so integer frames are exactly the renderer's.
"""
import importlib.util
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402


def _load_scene():
    if 'linco_scene' in sys.modules:
        return sys.modules['linco_scene']
    spec = importlib.util.spec_from_file_location('linco_scene', os.path.join(HERE, 'scene.py'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['linco_scene'] = mod
    spec.loader.exec_module(mod)
    return mod


LS = _load_scene()
import common as cm  # noqa: E402
import line as ln  # noqa: E402

FRAME_START, FRAME_END = LS.FRAME_START, LS.FRAME_END
STAGES = LS.STAGES
KEYS = [s[3] for s in STAGES]
DISSOLVES = LS.DISSOLVES


def _timeline():
    """[(shot, a, b)], VIEW {shot: view}, and per dissolve the (shot a, shot b) pair."""
    tl, view_of, pairs = [], {}, []
    seen = {}

    def name(v):
        seen[v] = seen.get(v, 0) + 1
        return v if seen[v] == 1 else '%s%d' % (v, seen[v])
    cur = name('ext')
    view_of[cur] = 'ext'
    start = FRAME_START
    for (f0, f1, a, b, mode) in DISSOLVES:
        assert view_of[cur] == a, (cur, a)
        nxt = name(b)
        view_of[nxt] = b
        tl.append([cur, start, f1])
        pairs.append((f0, f1, cur, nxt, mode))
        cur, start = nxt, f0
    tl.append([cur, start, FRAME_END])
    return [tuple(x) for x in tl], view_of, pairs


TIMELINE, VIEW, PAIRS = _timeline()


def plan(f):
    """[(shot, weight)] for frame f, exactly as render_seq.py composes it (scene.primary_view / dissolve_at /
    dissolve_weights: f0 renders a only, f1 b only; the weights of a 'dip' sum to < 1 in the middle)."""
    cur = TIMELINE[0][0]
    for (f0, f1, sa, sb, mode) in PAIRS:
        if f <= f0:
            return [(cur, 1.0)]
        if f < f1:
            wa, wb = LS.dissolve_weights(f, (f0, f1, None, None, mode))
            return [(sa, wa), (sb, wb)]
        cur = sb
    return [(cur, 1.0)]


# --------------------------------------------------------------------------- float-frame continuity
_cu_exposure_int = ln.cu_exposure


def _cu_exposure_cont(px_local, f):
    i = math.floor(f)
    t = f - i
    if t < 1e-9:
        return _cu_exposure_int(px_local, f)
    return cm.lerp(_cu_exposure_int(px_local, i), _cu_exposure_int(px_local, i + 1), t)


ln.cu_exposure = _cu_exposure_cont


# --------------------------------------------------------------------------- shots
# per-frame streak meshes (particles.write_streaks): line Cu atoms / Ar ions, hero SUS / Cu atoms, via ions / atoms
STREAKS = ['cu_atoms', 'ar_ions', 'hero_sus_atoms', 'hero_cu_atoms', 'via_ions', 'via_ti_atoms', 'via_cu_atoms']


def _curves_to_meshes():
    """The plasma racetracks are bevelled CURVE objects; the exporter takes meshes: replace each by a mesh object with
    the same name, transform, parent, materials, ray visibility and collections."""
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in [o for o in bpy.data.objects if o.type == 'CURVE']:
        me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        name = ob.name
        ob.name = name + '_curve'
        nob = bpy.data.objects.new(name, me)
        for c in ob.users_collection:
            c.objects.link(nob)
        nob.parent = ob.parent
        nob.matrix_world = ob.matrix_world.copy()
        for k in ('visible_camera', 'visible_shadow', 'visible_diffuse', 'visible_glossy', 'visible_transmission',
                  'hide_render'):
            setattr(nob, k, getattr(ob, k))
        bpy.data.objects.remove(ob)


# meshes rebuilt per frame (booleans / revolved films) with smooth faces split at sharp edges (set_sharp_from_angle,
# bevel boxes): the exporter's stable vertex split (vertex, flat face, UV) would average the normals across those
# edges; an Edge Split modifier (sharp edges only) at the end of the stack gives the same normals in Cycles and
# separate vertices to the exporter
SPLIT_SHARP = ['hero_sub0', 'hero_sub1', 'hero_ground', 'hero_mold', 'hero_die', 'hero_bumps', 'hero_passive',
               'film_sus1', 'film_cu', 'film_sus2', 'via_ti', 'via_cu', 'via_plate']


# the via films are clipped to the block by an EXACT boolean (via.py 'clip'): its section faces at the front plane
# (y = 0, normal -y) come out smooth-flagged; Blender's corner normals there are the face normal, but the exporter's
# stable split (vertex / flat face / UV) averages smooth corners per vertex, which bent them into a rounded rod. A
# Geometry Nodes step after the boolean flags exactly those faces flat (face normal -y AND on the plane: the conical
# wall's back faces also have normal.y down to -0.977), so they export with their face normal = Blender's look.
FLAT_SECTION = ['via_ti', 'via_cu', 'via_plate']


def _flat_section_group():
    ng = bpy.data.node_groups.get('rt_flat_section')
    if ng is not None:
        return ng
    ng = bpy.data.node_groups.new('rt_flat_section', 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N, L = ng.nodes, ng.links
    gi, go = N.new('NodeGroupInput'), N.new('NodeGroupOutput')
    ss = N.new('GeometryNodeSetShadeSmooth')
    ss.domain = 'FACE'
    ss.inputs['Shade Smooth'].default_value = False
    nrm, pos = N.new('GeometryNodeInputNormal'), N.new('GeometryNodeInputPosition')
    sn, sp = N.new('ShaderNodeSeparateXYZ'), N.new('ShaderNodeSeparateXYZ')
    c1 = N.new('FunctionNodeCompare')          # normal.y < -0.95
    c1.data_type, c1.operation = 'FLOAT', 'LESS_THAN'
    c1.inputs[1].default_value = -0.95
    c2 = N.new('FunctionNodeCompare')          # |position.y| < 1 mm (face centre, object space: the films sit at y 0)
    c2.data_type, c2.operation = 'FLOAT', 'LESS_THAN'
    c2.inputs[1].default_value = 0.001
    ab = N.new('ShaderNodeMath')
    ab.operation = 'ABSOLUTE'
    both = N.new('FunctionNodeBooleanMath')
    both.operation = 'AND'
    L.new(nrm.outputs['Normal'], sn.inputs[0])
    L.new(sn.outputs['Y'], c1.inputs[0])
    L.new(pos.outputs['Position'], sp.inputs[0])
    L.new(sp.outputs['Y'], ab.inputs[0])
    L.new(ab.outputs[0], c2.inputs[0])
    L.new(c1.outputs[0], both.inputs[0])
    L.new(c2.outputs[0], both.inputs[1])
    L.new(gi.outputs[0], ss.inputs['Geometry'])
    L.new(both.outputs[0], ss.inputs['Selection'])
    L.new(ss.outputs['Geometry'], go.inputs[0])
    return ng


def _split_sharp():
    for nm in SPLIT_SHARP:
        ob = bpy.data.objects.get(nm)
        if ob is None or ob.type != 'MESH':
            continue
        if nm in FLAT_SECTION:
            gn = ob.modifiers.new('rt_flat_section', 'NODES')
            gn.node_group = _flat_section_group()
        md = ob.modifiers.new('rt_edge_split', 'EDGE_SPLIT')
        md.use_edge_angle = False
        md.use_edge_sharp = True


class Shot:
    def __init__(self, S, name):
        self.S = S
        self.name = name
        self.view = VIEW[name]
        self.cam = LS.STATE['cam']
        self.exposure = float(bpy.context.scene.view_settings.exposure)      # scene-level -0.85
        self.transparent_glass = bool(bpy.context.scene.cycles.film_transparent_glass)

    def apply(self, f):
        LS.apply_frame(bpy.context.scene, f, self.view)
        # the streak meshes are rewritten in place (particles.write_streaks); a new data name per pose lets the
        # exporter see them as dynamic, so the ones export_rt.py lists as 'procedural' are left to scene.js
        Shot._pose_id += 1
        for nm in STREAKS:
            ob = bpy.data.objects.get(nm)
            if ob is not None and ob.data is not None:
                ob.data.name = '%s#%d' % (nm, Shot._pose_id)

    _pose_id = 0


class Scene:
    """Builds the whole scene (scene.build) and adds, per requested shot, a collection SHOT_<name> holding the view's
    collections and the camera (the view's collections stay where they are; only SHOT_<name> is exported)."""

    def __init__(self, shot_names):
        scene = LS.build()
        bpy.app.handlers.frame_change_pre.clear()      # the exporter poses explicitly (shot.apply)
        _curves_to_meshes()
        _split_sharp()
        self.scene = scene
        self.shots = {}
        for name in shot_names:
            coll = bpy.data.collections.new('SHOT_' + name)
            scene.collection.children.link(coll)
            for cn in LS.VIEW_COLLS[VIEW[name]]:
                coll.children.link(bpy.data.collections[cn])
            coll.objects.link(LS.STATE['cam'])
            self.shots[name] = Shot(self, name)
            # pose the view once now: the clean view swaps the section-face material on the mesh data, and the
            # exporter collects a shot's materials before it starts sampling
            a = [x[1] for x in TIMELINE if x[0] == name][0]
            self.shots[name].apply(a)
        self.current = None

    def activate(self, name, f):
        sh = self.shots[name]
        self.scene.camera = sh.cam
        self.scene.frame_current = int(f)
        sh.apply(f)
        self.current = name
        bpy.context.view_layer.update()


def setup_render(scene):
    LS.setup_render(scene)


def build_world():
    LS.build_world(bpy.context.scene)
