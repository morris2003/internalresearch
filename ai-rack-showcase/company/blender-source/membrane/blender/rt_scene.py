"""Real-time export adapter for the Mbranfiltra / Qflow (膜淨) hero: presents scene.py with the shot interface the shared
exporter expects (blender-source/tools/rt_export.py: TIMELINE, Scene([shot]), shot.apply(f), shot.cam, shot.exposure,
collection SHOT_<name>) in PAGE frames. Nothing in scene.py / lib / stages is changed; this file only wraps them.
Used by export_rt.py (and the census / check tools), which register it as the module `scene` before rt_export.run().

Page frames (company/membrane/index.html, SEQ.count 192) = add_intro.py's output: 8 hold frames of source frame 141
(the finished Qflow), 4 frames cross-dissolving 141 -> 0, then the 180 source frames (page = source + 12). So:
- every source shot is shifted by +12 (TIMELINE below), posed at source frame (page - 12);
- 'intro' = the module shot posed at source 141 - INTRO_DRIFT * page: page 0 is exactly the cover (poster) frame; with
  INTRO_DRIFT 0 (review pass 2) the hold stands still over page 0-7 exactly like the frames (a drift back along the
  module's own path, 0.25 source frames per page frame, was tried in pass 1: not approved by the owner);
- the intro -> dope dissolve runs over page 7-12 with the player's built-in rule (smoothstep of scene.plan's t =
  (f - 7) / 5; add_intro.py blends linearly 0.2 / 0.4 / 0.6 / 0.8 at 8-11: same window, eased ends);
- 'dope' starts at page 8 and is posed at source (page - 12) also below 0 (impeller turning, granules falling in, the
  camera still at its first key), so its motion runs on through page 12 instead of starting there;
- the module shot appears twice in scene.TIMELINE (104-160 and 172-179): the second is shot 'module2'.

Export-only changes (the Cycles render is unchanged):
- sponge iso-surfaces (lib.sponge, 0.8-1.4 M vertices each) are baked to plain meshes: faces no camera of the shots
  that show them can see are dropped, the rest is decimated (smooth skins collapsed last), AO from the wall itself
  (SPONGE, _bake_sponge); the ring sponge's decimation is view-dependent (VIEW_DEC: what the close-up cameras of page
  56-79 / 100-108 see keeps near full resolution);
- the ring / tff particle clouds are collapsed to one hidden point (COLLAPSE): company/membrane/rt/scene.js draws them
  (the module's fibre bundle could also get a self-AO point attribute, FIBRE_AO: off since the baked lighting);
- 'ring' (phase inversion): the two coagulation fronts are held at 1 / 1 while exporting, so the sponge is exported
  once, fully coagulated (= the shot's final state and the same geometry as 'scale1'); the fronts (scene's
  RingShot.fronts) are baked as extras 'fl' / 'fr' and company/membrane/rt/scene.js grows the sponge from them (per-
  vertex coag as the GN field computes it, amber dope solid ahead of the fronts);
- 'scale1' uses the very same sponge (same lib.sponge parameters): its sponge object is exported without geometry
  (hidden from the camera, no modifiers) and scene.js draws the ring shot's sponge geometry with the scale1 material.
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
    if 'mbf_scene' in sys.modules:
        return sys.modules['mbf_scene']
    spec = importlib.util.spec_from_file_location('mbf_scene', os.path.join(HERE, 'scene.py'))
    mod = importlib.util.module_from_spec(spec)
    sys.modules['mbf_scene'] = mod
    spec.loader.exec_module(mod)
    return mod


MS = _load_scene()
from lib import sponge as SP  # noqa: E402

OFF = 12                      # page frame = source frame + OFF (add_intro.py: 8 hold + 4 blend frames)
INTRO_SRC = 141               # add_intro.py --hold 141
INTRO_DRIFT = 0.0             # source frames per page frame during the intro (0: the cover holds still, as the frames)
FRAME_START, FRAME_END = 0, MS.FRAME_END + OFF

# sponge iso-surfaces: faces no camera of the shots that show them can see are dropped (ray casts from every second
# frame's camera, 480 x 360 rays, through the material's soft end fades), then the rest is decimated to about
# SPONGE_VERTS vertices (u16 indices) -> more detail where the reader looks
SPONGE = {
    # object: (target vertices, shots whose cameras see it, x beyond which the material is fading (rays go on),
    #          close-up SOURCE frame ranges per shot or None: see VIEW_DEC)
    'Ring sponge ring': (150000, ('ring', 'scale1'), lambda x: x < -0.33, {'ring': (44, 67), 'scale1': (88, 96)}),
    'TFF fibre': (54000, ('tff',), lambda x: abs(x) > 2.5, None),
}
# view-dependent decimation (ring sponge: key 04 = page 62 and the scale1 push-in look at it from close range; a uniform
# ~0.1 ratio read as shattered facets there). For the cameras of the close-up ranges, the first hit of every ray gives
# the polygon's screen scale k = px per world unit at 1200 px frame width; per vertex the largest k (3-ring max filter);
# decimate weight w = clip(1 - (k / K0)^2, 0, 1) (0 = collapsed last), with vertex_group_factor FACTOR, so what the
# close-ups see keeps (near) full resolution and the rest is decimated harder to meet the target.
VIEW_DEC = {'K0': 900.0, 'factor': 20.0}

# page-frame shots: (name, a, b, base shot name, source frame of the page frame f)
_SRC = {
    'intro': lambda f: INTRO_SRC - INTRO_DRIFT * f,
}
SHOTS = [('intro', 0, 11, 'module')]
_seen = {}
for (s, a, b) in MS.TIMELINE:
    _seen[s] = _seen.get(s, 0) + 1
    name = s if _seen[s] == 1 else '%s%d' % (s, _seen[s])
    a2 = a + OFF
    if s == 'dope':
        a2 = 8                # starts with the intro dissolve (posed below source 0 there)
    SHOTS.append((name, a2, b + OFF, s))
TIMELINE = [(n, a, b) for (n, a, b, _) in SHOTS]
BASE = {n: s for (n, a, b, s) in SHOTS}
STAGES = [(1, 0, 9, 'Qflow', 'The finished Qflow module (intro hold of source frame 141, then into the process)')] + \
         [(k + 1, a + OFF, b + OFF, nm, txt) for (k, a, b, nm, txt) in MS.STAGES]
KEYS = [0, 24, 36, 62, 84, 115, 132, 150, 178]       # the page's data-key frames (#stepList)


def src_frame(name, f):
    if name in _SRC:
        return _SRC[name](f)
    return f - OFF


def plan(f):
    """[(shot, weight)] at integer page frame f (the player's own rule: scene.plan's smoothstep over each overlap)."""
    active = [(s, a, b) for (s, a, b) in TIMELINE if a <= f <= b]
    if len(active) == 1:
        return [(active[0][0], 1.0)]
    (s0, a0, b0), (s1, a1, b1) = active[0], active[1]
    w = MS.C.smoothstep((f - a1 + 1) / float(b0 - a1 + 2))
    return [(s0, 1.0 - w), (s1, w)]


COLLAPSE = {'ring': ('pc_w', 'pc_s'), 'tff': ('pc_big', 'pc_small')}


class Shot:
    def __init__(self, name, base):
        self.name = name
        self.base = base
        self.cam = base.cam
        self.exposure = getattr(base, 'exposure', 0.0)
        self.transparent_glass = getattr(base, 'transparent_glass', True)

    def apply(self, f):
        t = src_frame(self.name, f)
        if BASE[self.name] == 'ring' and getattr(self.base, 'variant', '') == 'ring':
            # export the fully coagulated sponge once (scene.js grows it from the baked fronts): the fronts stay at
            # 1 / 1 (set once in Scene); RingShot.apply's set_input calls are skipped, or the 3.3 M-voxel iso-surface
            # would be re-evaluated (and decimated) at every sample
            set_input = SP.set_input
            SP.set_input = lambda ob, name, value: None
            try:
                self.base.apply(t)
            finally:
                SP.set_input = set_input
        else:
            self.base.apply(t)
        # particles company/membrane/rt/scene.js generates from the stages' formulas at the float frame: one hidden
        # point each in the bake (it keeps their prototype mesh and material)
        for attr in COLLAPSE.get(BASE[self.name], ()):
            pc = getattr(self.base, attr, None)
            if pc is not None:
                MS.C.set_points(pc, [], [])


SKIN = (0.615, 0.99, 1.0, 0.5)      # radius below / above which a vertex is on a skin; decimate group factor; skin weight


def _cameras(base_shot, shot_names, coll, close=None):
    """(location, 3x3 rotation, lens, close-up) of the cameras of the given shots, every second source frame (close-up:
    the source frame lies in close[shot]); the close-up ranges are also sampled at every frame."""
    from mathutils import Matrix
    from stages import s3_ring
    out = []
    for nm in shot_names:
        a, b = [(x, y) for (s, x, y) in MS.TIMELINE if s == nm][0]
        if nm == base_shot.name or (nm == 'ring' and getattr(base_shot, 'variant', '') == 'ring'):
            sh = base_shot
            tmp = None
        else:      # scale1 (same sponge as ring): its camera from a temporary RingShot without its sponge
            tmp = bpy.data.collections.new('rt_tmp_' + nm)
            bpy.context.scene.collection.children.link(tmp)
            sh = s3_ring.RingShot(tmp, 'scale1')
            bpy.data.objects.remove(sh.sp)
        set_input = SP.set_input
        SP.set_input = lambda ob, name, value: None
        try:
            cr = (close or {}).get(nm)
            fr = set(range(a, b + 1, 2)) | (set(range(cr[0], cr[1] + 1)) if cr else set())
            for f in sorted(fr):
                sh.apply(f)
                c = sh.cam
                M = Matrix.LocRotScale(c.location, c.rotation_quaternion, (1, 1, 1))
                out.append((M.translation.copy(), M.to_3x3(), c.data.lens, bool(cr and cr[0] <= f <= cr[1])))
        finally:
            SP.set_input = set_input
        if tmp is not None:
            for o in list(tmp.objects):
                bpy.data.objects.remove(o)
            bpy.data.collections.remove(tmp)
    return out


def _bake_sponge(ob, base_shot, coll):
    """Evaluate the GN iso-surface, drop faces no shot camera sees, decimate the rest, store as a plain mesh."""
    import bmesh
    import numpy as np
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    target, shots, fading, close = SPONGE[ob.name]
    dg = bpy.context.evaluated_depsgraph_get()
    me = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
    for md in list(ob.modifiers):
        ob.modifiers.remove(md)
    ob.data = me
    me.calc_loop_triangles()
    nv, nt = len(me.vertices), len(me.loop_triangles)
    co = np.empty(nv * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(nv, 3)
    tv = np.empty(nt * 3, np.int64); me.loop_triangles.foreach_get('vertices', tv); tv = tv.reshape(nt, 3)
    tp = np.empty(nt, np.int64); me.loop_triangles.foreach_get('polygon_index', tp)
    bvh = BVHTree.FromPolygons(co.tolist(), tv.tolist())
    cx = co[tv].mean(axis=1)[:, 0]
    seen = np.zeros(len(me.polygons), bool)
    W, H = 480, 360
    cams = _cameras(base_shot, shots, coll, close)
    kmax = np.zeros(len(me.polygons), np.float32)      # close-up screen scale (px per unit at 1200 px width)
    jj, ii = np.mgrid[0:H, 0:W]
    u = ((ii + 0.5) / W - 0.5).reshape(-1)
    v = ((jj + 0.5) / H - 0.5).reshape(-1)
    for (P, R, lens, cl) in cams:
        D = np.stack([u * 36.0 / lens, v * 27.0 / lens, -np.ones_like(u)], 1) @ np.array(R).T
        D /= np.linalg.norm(D, axis=1, keepdims=True)
        fwd = Vector(tuple(np.array(R) @ np.array([0.0, 0.0, -1.0])))
        fpx = lens / 36.0 * 1200.0
        for d in D.tolist():
            d = Vector(d)
            o = P
            for j in range(6):
                hit, _n, k, dist = bvh.ray_cast(o, d)
                if hit is None:
                    break
                seen[tp[k]] = True
                if cl and j == 0:
                    kk = fpx / max(1e-6, (hit - P).dot(fwd))
                    if kk > kmax[tp[k]]:
                        kmax[tp[k]] = kk
                if not fading(float(cx[k])):
                    break
                o = hit + d * 1e-4
    # dilate 3 rings (rays between small faces)
    pv = np.empty(len(me.loops), np.int64); me.loops.foreach_get('vertex_index', pv)
    ls = np.empty(len(me.polygons), np.int64); me.polygons.foreach_get('loop_start', ls)
    lt = np.empty(len(me.polygons), np.int64); me.polygons.foreach_get('loop_total', lt)
    pid = np.repeat(np.arange(len(me.polygons)), lt)
    for _ in range(3):
        vs = np.zeros(nv, bool)
        vs[pv[seen[pid]]] = True
        seen = np.zeros_like(seen)
        np.logical_or.at(seen, pid, vs[pv])
    # per vertex: the largest close-up screen scale of its polygons, max-filtered over 3 rings (smooth transition)
    kv = np.zeros(nv, np.float32)
    np.maximum.at(kv, pv, kmax[pid])
    for _ in range(3):
        kp = np.zeros(len(me.polygons), np.float32)
        np.maximum.at(kp, pid, kv[pv])
        np.maximum.at(kv, pv, kp[pid])
    ka = me.attributes.new('rt_k', 'FLOAT', 'POINT')
    ka.data.foreach_set('value', kv.tolist())
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    drop = [f for f in bm.faces if not seen[f.index]]
    bmesh.ops.delete(bm, geom=drop, context='FACES')
    bm.to_mesh(me)
    bm.free()
    kept = len(me.vertices)
    ratio = min(1.0, target / max(1, kept))
    if ratio < 0.999:
        md = ob.modifiers.new('rt_decimate', 'DECIMATE')
        md.ratio = ratio
        # the smooth skins (lumen r = 0.6, outer r = 1.0): collapsed last, so they keep enough vertices not to fold
        # into overlapping slivers (dark streaks on the TFF lumen wall at ratio < 0.1)
        vg = ob.vertex_groups.new(name='rt_skin')
        vco = np.empty(len(ob.data.vertices) * 3, np.float32); ob.data.vertices.foreach_get('co', vco)
        vco = vco.reshape(-1, 3)
        r = np.sqrt(vco[:, 1] ** 2 + vco[:, 2] ** 2)
        # Blender's collapse adds edge length x (2 - w1 - w2) x factor to an edge's cost: weight 1 = plain, lower =
        # collapsed later
        sk = (r < SKIN[0]) | (r > SKIN[1])
        if close:
            # view-dependent (VIEW_DEC): the skin weight is rescaled so far-away skins keep today's priority
            fac = VIEW_DEC['factor']
            kk = np.empty(len(ob.data.vertices), np.float32)
            ob.data.attributes['rt_k'].data.foreach_get('value', kk)
            w = np.where(sk, 1.0 - (1.0 - SKIN[3]) * SKIN[2] / fac, 1.0)
            w = np.minimum(w, np.clip(1.0 - (kk / VIEW_DEC['K0']) ** 2, 0.0, 1.0))
            print('[rt_scene] %s view-dependent: k p50 %.0f p90 %.0f max %.0f; vertices with k >= K0 x 0.5 / 0.7 / 1 / 1.4: '
                  '%d / %d / %d / %d' % (ob.name, np.percentile(kk, 50), np.percentile(kk, 90), kk.max(),
                                         *[int((kk >= VIEW_DEC['K0'] * q).sum()) for q in (0.5, 0.7, 1.0, 1.4)]), flush=True)
            for wv in np.unique(np.round(w, 3)):
                vg.add(np.nonzero(np.abs(w - wv) < 5e-4)[0].tolist(), float(wv), 'REPLACE')
            md.vertex_group_factor = fac
        else:
            vg.add(np.nonzero(~sk)[0].tolist(), 1.0, 'REPLACE')
            vg.add(np.nonzero(sk)[0].tolist(), SKIN[3], 'REPLACE')
            md.vertex_group_factor = SKIN[2]
        md.vertex_group = 'rt_skin'
        dg = bpy.context.evaluated_depsgraph_get()
        me2 = bpy.data.meshes.new_from_object(ob.evaluated_get(dg), preserve_all_data_layers=True, depsgraph=dg)
        ob.modifiers.remove(md)
        ob.data = me2
    if 'rt_k' in ob.data.attributes:
        ob.data.attributes.remove(ob.data.attributes['rt_k'])
    ob.data.name = ob.name
    print('[rt_scene] %s: %d -> %d visible (%d cameras) -> %d vertices' % (ob.name, nv, kept, len(cams), len(ob.data.vertices)), flush=True)


# module (qflow.glb) fibre bundle: Cycles shades the gaps between the fibres (they shadow each other). Its ambient
# occlusion (rays within FIBRE_AO[1] hitting the bundle itself) is computed here once per export run and stored as the
# point attribute 'rt_fibre_ao' on the bundle's base mesh (the Subdivision modifier interpolates it); the fibre
# materials get an UNCONNECTED Attribute node reading it (export only: the graph's output is unchanged), so the
# exporter writes it as _attr_rt_fibre_ao, and company/membrane/rt/scene.js darkened the direct light with it.
# Off since the baked lighting (export_rt CONFIG 'light'): the bundle's lightmap holds that shading, and scene.js
# evaluates no highlights on the fibres (its NO_HL), so the attribute would only add 0.3 MB to scene.glb.
FIBRE_AO = (('Fibre mPES A', 'Fibre mPES B', 'Fibre mPES C'), 0.05, 'mPES fibers (illustration)', 'rt_fibre_ao')
FIBRE_AO_ON = False
_AO_CACHE = {}


def _self_ao(me, dist, n=24):
    """Fraction of n cosine-weighted rays from each vertex that hit nothing of the mesh itself within dist."""
    import numpy as np
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree
    nv = len(me.vertices)
    co = np.empty(nv * 3, np.float32); me.vertices.foreach_get('co', co); co = co.reshape(nv, 3)
    no = np.empty(nv * 3, np.float32); me.vertices.foreach_get('normal', no); no = no.reshape(nv, 3)
    me.calc_loop_triangles()
    tv = np.empty(len(me.loop_triangles) * 3, np.int64); me.loop_triangles.foreach_get('vertices', tv)
    bvh = BVHTree.FromPolygons(co.tolist(), tv.reshape(-1, 3).tolist())
    g = (1 + 5 ** 0.5) / 2
    k = np.arange(n); u = (k + 0.5) / n; phi = 2 * np.pi * ((k / g) % 1.0)
    D = np.stack([np.sqrt(u) * np.cos(phi), np.sqrt(u) * np.sin(phi), np.sqrt(np.maximum(0, 1 - u))], 1)
    t = np.where(np.abs(no[:, :1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
    T = np.cross(no, t); T /= np.maximum(np.linalg.norm(T, axis=1, keepdims=True), 1e-12)
    B = np.cross(no, T)
    out = np.ones(nv, np.float32)
    eps = max(1e-5, dist * 1e-3)
    for i in range(nv):
        o = Vector((co[i] + no[i] * eps).tolist())
        W = T[i][None] * D[:, :1] + B[i][None] * D[:, 1:2] + no[i][None] * D[:, 2:3]
        hit = 0
        for w in W.tolist():
            if bvh.ray_cast(o, Vector(w), dist)[0] is not None:
                hit += 1
        out[i] = 1.0 - hit / n
    return out


def _fibre_ao(coll):
    mats, dist, obname, attr = FIBRE_AO
    ob = coll.all_objects.get(obname) if hasattr(coll.all_objects, 'get') else None
    if ob is None or ob.type != 'MESH':
        return
    me = ob.data
    key = (obname, len(me.vertices))
    if key not in _AO_CACHE:
        _AO_CACHE[key] = _self_ao(me, dist)
    a = me.attributes.get(attr) or me.attributes.new(attr, 'FLOAT', 'POINT')
    a.data.foreach_set('value', _AO_CACHE[key].tolist())
    for mn in mats:
        m = bpy.data.materials.get(mn)
        if m is not None and not any(n.bl_idname == 'ShaderNodeAttribute' and n.attribute_name == attr for n in m.node_tree.nodes):
            at = m.node_tree.nodes.new('ShaderNodeAttribute')
            at.name = at.label = 'rt fibre AO (export only, unconnected)'
            at.attribute_name = attr


def _prepare(name, coll, base):
    if BASE[name] == 'module' and FIBRE_AO_ON:
        _fibre_ao(coll)
    for ob in list(coll.all_objects):
        if ob.type != 'MESH' or 'sponge' not in ob.modifiers:
            continue
        if BASE[name] == 'scale1':
            # drawn by scene.js with the ring shot's geometry: no geometry here
            for md in list(ob.modifiers):
                ob.modifiers.remove(md)
            ob.visible_camera = False
            # a camera-invisible box over the sponge's extent (x -SEG..0, radius RO; never exported: cam false), so the
            # light bake (export_rt CONFIG light 'mover' scale1) bakes an irradiance volume for scene.js's sponge
            mats = list(ob.data.materials)
            me = bpy.data.meshes.new(ob.name + ' bounds')
            xs, r = (-0.72, 0.02), 1.02
            me.from_pydata([(x, y, z) for x in xs for y in (-r, r) for z in (-r, r)], [],
                           [(0, 1, 3, 2), (4, 6, 7, 5), (0, 4, 5, 1), (2, 3, 7, 6), (0, 2, 6, 4), (1, 5, 7, 3)])
            for m in mats:
                me.materials.append(m)
            ob.data = me
            continue
        if BASE[name] == 'ring':
            SP.set_input(ob, 'front_l', 1.0)
            SP.set_input(ob, 'front_r', 1.0)
        if ob.name in SPONGE:
            # AO of the wall from the wall itself (export only): the exporter would also count the particle
            # spheres present at its reference sample, leaving dark smudges on the lumen skin
            for m in ob.data.materials:
                for n in (m.node_tree.nodes if m and m.node_tree else []):
                    if n.bl_idname == 'ShaderNodeAmbientOcclusion':
                        n.only_local = True
            _bake_sponge(ob, base, coll)


class Scene:
    def __init__(self, shot_names, glb=MS.DEFAULT_GLB):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        MS.build_world()
        self.shots = {}
        for name in shot_names:
            base = BASE[name]
            modname, kw = MS.SHOT_MODULES[base]
            mod = importlib.import_module(modname)
            coll = bpy.data.collections.new('SHOT_' + name)
            self.scene.collection.children.link(coll)
            b = mod.build(coll, glb=glb, **kw)
            b.name = base
            _prepare(name, coll, b)
            self.shots[name] = Shot(name, b)
        self.current = None

    def activate(self, name, f):
        vl = bpy.context.view_layer
        for lc in vl.layer_collection.children:
            lc.exclude = (lc.name != 'SHOT_' + name)
        sh = self.shots[name]
        self.scene.camera = sh.cam
        self.scene.frame_current = int(math.floor(f))
        sh.apply(f)
        self.scene.view_settings.exposure = sh.exposure
        self.scene.cycles.film_transparent_glass = sh.transparent_glass
        self.current = name
        vl.update()


def build_world():
    MS.build_world()


def setup_render(scene, samples=32, res=(1200, 900)):
    MS.setup_render(scene, samples=samples, res=res)
