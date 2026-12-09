"""Cycles light baking for the real-time heroes (bake feature 'baked'; called by rt_export.export_shot).

Why: the WebGL player used to evaluate every shot's 6-13 Blender area lights per pixel (LTC + Cycles spread), which
costs 30-190 ms per frame on integrated GPUs. Here the shot's lighting is computed ONCE by Cycles (GPU) and the player
only looks it up:

    lightmap   static lit objects (visible to the camera, not moving): diffuse irradiance (Cycles DIFFUSE pass,
               direct + indirect, no colour) in a per-shot atlas; the player multiplies it with the material's own
               diffuse colour from the node graph (procedural detail stays sharp, animated albedo keeps working)
    AO         ambient occlusion of the same atlas (half size): specular occlusion of the environment reflections
    layers     lights whose energy / visibility / place changes during the shot (UV flash, heaters, plasma glow):
               one extra irradiance map per group of lights that change together, at the group's peak energy; the
               player adds it scaled by the group's energy track
    volume     an irradiance volume (ambient cube per probe, base + layers + openness) for everything lit that is not
               in the lightmap: moving parts, rebuilt meshes, point instancers, scene.js geometry
    catcher    the shadow-catcher floor's shadow (1 - lit with the objects / lit without them), as Cycles' catcher
    env        a 360 deg capture of what glossy rays see (the world + the lights visible to glossy rays), resampled
               into three.js' equirect convention: the specular reflections of every lit material

Objects are classified on a coarse pass over the shot (posed with the scene's own shot.apply(t)), lit or not by what
they render with (rendered_mats: the evaluated object's materials, Geometry Nodes' Set Material and instances included):
    static     still (same world matrix as at the bake frame) for >= cfg 'still' (0.5) of the shot -> lightmap, and it
               shadows the others in the bake
    mover      everything else -> volume lighting; left out of the bake's shadows and bounces (its shadow would be
               frozen in place while it moves)
    instancer  (GN point clouds, depsgraph instances) -> volume lighting; one that stands still still casts into the
               lightmap / catcher bakes
Short-lived objects (rendered for < 'still' of the shot) are lightmapped but cast nothing in the bake.

Files (in the page's rt/ folder, next to scene.glb): lm/<shot>.webp (desktop atlas), lm/<shot>-m.webp (half size),
lm/<shot>-ao.webp, lm/<shot>-l<k>.webp, lm/<shot>-c.webp (catcher), lm/<shot>-env.webp (environment, lossless).
Encodings (all RGB, no alpha: browsers premultiply decoded alpha):
    irradiance  e = (c / (c + k)) ^ (1 / 2.2), k = the shot's median lit irradiance  ->  c = k t / (1 - t), t = e ^ 2.2
    env         e = (log2(c + 2^-16) - LO) / (HI - LO), LO -16, HI 8 (lossless WebP)
    ao, catcher plain 0..1 (shadow: 1 = full shadow)
The volume (half floats) goes into bake.bin. The shot's 'light' entry in bake.json describes all of it (FORMAT.md).
"""
import math
import os
import time

import numpy as np

import bpy
from mathutils import Matrix, Vector

VIS = ('visible_camera', 'visible_diffuse', 'visible_glossy', 'visible_transmission', 'visible_volume_scatter',
       'visible_shadow')
UNLIT = {'ShaderNodeBsdfTransparent', 'ShaderNodeHoldout', 'ShaderNodeEmission', 'ShaderNodeBackground',
         'ShaderNodeOutputMaterial', 'ShaderNodeAddShader', 'ShaderNodeMixShader'}
ENV_LO, ENV_HI = -16.0, 8.0


# =============================================================================================== helpers
def gpu_setup(scn, log):
    scn.render.engine = 'CYCLES'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for kind in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            devs = [d for d in prefs.devices if d.type == kind]
        except Exception:      # noqa
            devs = []
        if devs:
            for d in prefs.devices:
                d.use = d.type == kind
            scn.cycles.device = 'GPU'
            log('  [light] Cycles device %s: %s' % (kind, ', '.join(d.name for d in devs)))
            return kind
    scn.cycles.device = 'CPU'
    log('  [light] Cycles device CPU (no GPU found)')
    return 'CPU'


def tree_is_lit(nt, seen=None):
    """Does a shader graph contain a BSDF that reacts to light (anything but transparent / holdout / emission)?"""
    if nt is None:
        return False
    seen = seen if seen is not None else set()
    for n in nt.nodes:
        t = n.bl_idname
        if t.startswith('ShaderNodeBsdf') or t in ('ShaderNodeSubsurfaceScattering', 'ShaderNodeEeveeSpecular'):
            if t not in UNLIT:
                return True
        if t == 'ShaderNodeGroup' and n.node_tree is not None and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            if tree_is_lit(n.node_tree, seen):
                return True
    return False


def tree_has_diffuse(nt, seen=None):
    """Does a graph have a diffuse closure (Diffuse / Translucent / SSS / Toon / Sheen BSDF, or a Principled BSDF that
    is not fully metallic)? Objects without one store nothing in the lightmap (Cycles' diffuse light pass is 0 there):
    they keep a small atlas share, only for the AO that occludes their reflections."""
    if nt is None:
        return False
    seen = seen if seen is not None else set()
    for n in nt.nodes:
        t = n.bl_idname
        if t in ('ShaderNodeBsdfDiffuse', 'ShaderNodeBsdfTranslucent', 'ShaderNodeSubsurfaceScattering',
                 'ShaderNodeBsdfToon', 'ShaderNodeBsdfSheen'):
            return True
        if t == 'ShaderNodeBsdfPrincipled':
            m = n.inputs.get('Metallic')
            if m is None or m.is_linked or float(m.default_value) < 0.999:
                return True
        if t == 'ShaderNodeGroup' and n.node_tree is not None and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            if tree_has_diffuse(n.node_tree, seen):
                return True
    return False


def obj_has_diffuse(ob):
    return any(s.material is not None and s.material.use_nodes and tree_has_diffuse(s.material.node_tree)
               for s in ob.material_slots)


def obj_is_lit(ob):
    """(material slots only; the classification uses rendered_mats: what the evaluated object really renders with)"""
    if ob.type != 'MESH':
        return False
    for slot in ob.material_slots:
        m = slot.material
        if m is not None and m.use_nodes and tree_is_lit(m.node_tree):
            return True
    return False


def mat_is_lit(m, memo):
    if m is None or not m.use_nodes:
        return False
    if m.name not in memo:
        memo[m.name] = tree_is_lit(m.node_tree)
    return memo[m.name]


def instance_info(dg):
    """{original object name: {'mats': [materials], 'lo', 'hi' (world bbox) or None}} of the instances each object
    makes at the current pose (depsgraph.object_instances: Geometry Nodes instances that are not realised, vertex / face
    instancing, collection instances). A realised instance (lib.common.point_cloud: Realize Instances + Set Material)
    is part of the instancer's own evaluated mesh instead. Instances scaled to 0 (hidden points) add no bbox."""
    out = {}
    seen = set()
    for inst in dg.object_instances:
        if not inst.is_instance or inst.parent is None:
            continue
        nm = inst.parent.original.name
        ob = inst.object
        e = out.setdefault(nm, {'mats': [], 'lo': None, 'hi': None})
        key = (nm, ob.data.as_pointer() if ob.data is not None else ob.name)
        if key not in seen:
            seen.add(key)
            e['mats'].extend(s.material.original for s in ob.material_slots if s.material is not None)
        M = inst.matrix_world
        if abs(M.to_3x3().determinant()) < 1e-18:
            continue
        for c in ob.bound_box:
            p = M @ Vector(c)
            e['lo'] = p.copy() if e['lo'] is None else Vector((min(e['lo'].x, p.x), min(e['lo'].y, p.y), min(e['lo'].z, p.z)))
            e['hi'] = p.copy() if e['hi'] is None else Vector((max(e['hi'].x, p.x), max(e['hi'].y, p.y), max(e['hi'].z, p.z)))
    return out


def rendered_mats(ob, dg, inst=None):
    """The materials `ob` renders with at the current pose: the evaluated object's material slots (Geometry Nodes' Set
    Material included, object-linked slots resolved) at the material indices its evaluated faces use (a realised point
    cloud's slots also list the prototype's material, which no face keeps), plus its instances' (inst: instance_info).
    The original's slots alone missed every material a GN tree sets: point clouds were classed 'unlit' and cast their
    bake-frame shadows into the lightmap."""
    ev = ob.evaluated_get(dg)
    slots = [s.material.original if s.material is not None else None for s in ev.material_slots]
    mats = []
    me = ev.data if ev.type == 'MESH' else None
    n = len(me.polygons) if me is not None else 0
    if slots and n:
        mi = np.empty(n, np.int32)
        me.polygons.foreach_get('material_index', mi)
        mats = [slots[i] for i in np.unique(np.clip(mi, 0, len(slots) - 1))]
    if inst and ob.name in inst:
        mats += inst[ob.name]['mats']
    return [m for m in dict.fromkeys(mats) if m is not None]


def geo_bbox(ob, dg, inst=None):
    """World bbox (lo, hi) of what `ob` renders at the current pose, or None: its evaluated faces of non-zero area and
    its instances (inst: instance_info). For instancers, whose bound_box also holds the hidden points (radius 0;
    lib.common.set_points parks an empty cloud at z = -1e4), which would stretch the irradiance volume."""
    ev = ob.evaluated_get(dg)
    me = ev.data if ev.type == 'MESH' else None
    lo = hi = None
    n = len(me.polygons) if me is not None else 0
    if n:
        ar = np.empty(n, np.float32)
        me.polygons.foreach_get('area', ar)
        lt = np.empty(n, np.int32)
        me.polygons.foreach_get('loop_total', lt)
        lv = np.empty(len(me.loops), np.int32)
        me.loops.foreach_get('vertex_index', lv)
        vi = np.unique(lv[np.repeat(ar > 0, lt)])           # loops are stored face by face, in face order
        if vi.size:
            co = np.empty(len(me.vertices) * 3, np.float32)
            me.vertices.foreach_get('co', co)
            P = co.reshape(-1, 3)[vi].astype(np.float64)
            M = np.array(ev.matrix_world)
            P = P @ M[:3, :3].T + M[:3, 3]
            lo, hi = Vector(P.min(0)), Vector(P.max(0))
    e = inst.get(ob.name) if inst else None
    if e and e['lo'] is not None:
        lo = e['lo'] if lo is None else Vector((min(lo.x, e['lo'].x), min(lo.y, e['lo'].y), min(lo.z, e['lo'].z)))
        hi = e['hi'] if hi is None else Vector((max(hi.x, e['hi'].x), max(hi.y, e['hi'].y), max(hi.z, e['hi'].z)))
    return None if lo is None else (lo, hi)


def mat_close(A, B, size):
    """Same pose within 1.5 % of the object's size (translation) and ~1.5 deg (rotation / scale)."""
    tol = max(size, 1e-6) * 0.015
    if (A.translation - B.translation).length > tol:
        return False
    a3, b3 = A.to_3x3(), B.to_3x3()
    for i in range(3):
        if (a3.col[i] - b3.col[i]).length > 0.026 * max(a3.col[i].length, 1e-9):
            return False
    return True


def world_bbox(ob, dg=None):
    pts = [ob.matrix_world @ Vector(c) for c in ob.bound_box]
    lo = Vector((min(p.x for p in pts), min(p.y for p in pts), min(p.z for p in pts)))
    hi = Vector((max(p.x for p in pts), max(p.y for p in pts), max(p.z for p in pts)))
    return lo, hi


def project(cam, scn, p):
    """World point -> (x, y) in a 1200 x 900 frame (None behind the camera)."""
    from bpy_extras.object_utils import world_to_camera_view
    co = world_to_camera_view(scn, cam, p)
    if co.z <= 0:
        return None
    return co.x * 1200.0, co.y * 900.0


def light_state(ob):
    d = ob.data
    return (0.0 if ob.hide_render else float(d.energy), tuple(round(float(x), 4) for x in d.color),
            float(getattr(d, 'spot_size', 0.0)))


def set_vis(ob, **kw):
    for k, v in kw.items():
        setattr(ob, k, v)


def encode_irr(c, k):
    c = np.maximum(np.nan_to_num(c, nan=0.0, posinf=1e4), 0.0)
    t = c / (c + k)
    return np.clip(t ** (1.0 / 2.2), 0.0, 1.0)


def robust_k(texels, pct=50.0):
    """Encoding scale of an irradiance map: the median (or cfg 'k_pct' percentile) of the texels that receive light at
    all (many atlas texels face away from every light; a median over all of them can be ~0, which would saturate the
    encoding)."""
    if texels is None or not texels.size:
        return 1.0
    v = np.asarray(texels, np.float64).reshape(-1, texels.shape[-1]).mean(-1)
    v = v[np.isfinite(v)]
    if not v.size or v.max() <= 0:
        return 1.0
    nz = v[v > v.max() * 1e-3]
    return float(max(np.percentile(nz, pct) if pct != 50.0 else np.median(nz), v.max() * 1e-3, 1e-12))


def save_webp(path, rgb01, lossless=False, quality=90):
    from PIL import Image
    os.makedirs(os.path.dirname(path), exist_ok=True)
    a = (np.clip(rgb01, 0, 1) * 255.0 + 0.5).astype(np.uint8)
    if a.ndim == 2:
        a = np.stack([a, a, a], -1)
    im = Image.fromarray(a, 'RGB')
    if lossless:
        im.save(path, 'WEBP', lossless=True, quality=100, method=6)
    else:
        im.save(path, 'WEBP', quality=quality, method=6)
    return os.path.getsize(path)


def webp_q(L, kind, default):
    """cfg 'quality': a number (the lightmap's WebP quality, as before) or {kind: quality}, kind 'lm' (the lightmap),
    'm' (its half-size copy for the 'low' tier), 'ao', 'layer', 'catcher'; kinds not given keep their defaults"""
    q = L.get('quality')
    if isinstance(q, dict):
        return int(q.get(kind, default))
    return int(q) if (q is not None and kind == 'lm') else default


def downsample(a, f=2):
    h, w = a.shape[:2]
    h2, w2 = h // f, w // f
    a = a[:h2 * f, :w2 * f]
    return a.reshape(h2, f, w2, f, *a.shape[2:]).mean(axis=(1, 3))


def diffuse_floor(mats, eps=0.01):
    """Mix a little white diffuse into every material's surface for the lightmap bakes (returns the undo function).
    Cycles' DIFFUSE pass without colour is the diffuse light divided by the diffuse colour, so the irradiance comes out
    right for every surface, also one that has no diffuse closure at the bake frame (faded out by a holdout / alpha time
    fade, glass, polished metal); 1 % barely changes the shadows and bounce the material gives the others."""
    undo = []
    for m in mats:
        if m is None or not m.use_nodes or m.node_tree is None:
            continue
        nt = m.node_tree
        outs = [n for n in nt.nodes if n.bl_idname == 'ShaderNodeOutputMaterial' and n.target in ('ALL', 'CYCLES')]
        outs = [n for n in outs if n.is_active_output] or outs
        if not outs or not outs[0].inputs['Surface'].is_linked:
            continue
        o = outs[0]
        src = o.inputs['Surface'].links[0].from_socket
        d = nt.nodes.new('ShaderNodeBsdfDiffuse')
        d.inputs['Color'].default_value = (1, 1, 1, 1)
        mx = nt.nodes.new('ShaderNodeMixShader')
        mx.inputs['Fac'].default_value = eps
        nt.links.new(src, mx.inputs[1])
        nt.links.new(d.outputs[0], mx.inputs[2])
        nt.links.new(mx.outputs[0], o.inputs['Surface'])
        undo.append((nt, o, src, d, mx))

    def restore():
        for nt, o, src, d, mx in undo:
            nt.links.new(src, o.inputs['Surface'])
            nt.nodes.remove(mx)
            nt.nodes.remove(d)
    return restore


def blur(a, sigma):
    """Separable Gaussian blur of a 2D array (edges clamped)."""
    r = max(1, int(math.ceil(3 * sigma)))
    x = np.arange(-r, r + 1)
    k = np.exp(-x * x / (2 * sigma * sigma))
    k /= k.sum()
    p = np.pad(a, ((r, r), (0, 0)), mode='edge')
    a = sum(k[i] * p[i:i + a.shape[0]] for i in range(2 * r + 1))
    p = np.pad(a, ((0, 0), (r, r)), mode='edge')
    return sum(k[i] * p[:, i:i + a.shape[1]] for i in range(2 * r + 1))


def dilate(img, mask, n=6):
    """Grow covered texels into empty ones (n steps): keeps bilinear / mip lookups at island edges clean."""
    img = img.copy()
    m = mask.copy()
    for _ in range(n):
        acc = np.zeros_like(img)
        cnt = np.zeros(m.shape, np.float32)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            sm = np.roll(np.roll(m, dy, 0), dx, 1)
            si = np.roll(np.roll(img, dy, 0), dx, 1)
            acc += si * sm[..., None] if img.ndim == 3 else si * sm
            cnt += sm
        new = (~m) & (cnt > 0)
        if not new.any():
            break
        if img.ndim == 3:
            img[new] = acc[new] / cnt[new][:, None]
        else:
            img[new] = acc[new] / cnt[new]
        m = m | new
    return img


# =============================================================================================== bake helpers
class Baker:
    def __init__(self, scn, log, samples):
        self.scn = scn
        self.log = log
        self.samples = samples
        self.tmp_mats = []

    def image(self, name, w, h):
        img = bpy.data.images.new(name, w, h, alpha=False, float_buffer=True)
        img.colorspace_settings.name = 'Non-Color'
        return img

    def bake(self, objs, img, kind='DIFFUSE', passes=('DIRECT', 'INDIRECT'), samples=None, margin=8):
        """Cycles bake of `objs` into `img` (every material of theirs gets `img` as its active image node)."""
        mats = set()
        for o in objs:
            for s in o.material_slots:
                if s.material is not None:
                    mats.add(s.material)
        added = []
        for m in mats:
            if not m.use_nodes:
                m.use_nodes = True
            nt = m.node_tree
            n = nt.nodes.new('ShaderNodeTexImage')
            n.name = '__rt_bake'
            n.image = img
            nt.nodes.active = n
            added.append((m, n))
        bpy.ops.object.select_all(action='DESELECT')
        for o in objs:
            o.select_set(True)
        bpy.context.view_layer.objects.active = objs[0]
        self.scn.cycles.samples = samples or self.samples
        t = time.time()
        try:
            bpy.ops.object.bake(type=kind, pass_filter=set(passes), margin=margin, margin_type='EXTEND',
                                target='IMAGE_TEXTURES', use_clear=True, use_selected_to_active=False)
        finally:
            for m, n in added:
                m.node_tree.nodes.remove(n)
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)[::-1].copy()          # rows top first
        self.log('    bake %s %dx%d %d objects %d spp: %.1fs' % (kind, w, h, len(objs), self.scn.cycles.samples,
                                                                time.time() - t))
        bad = ~np.isfinite(px[..., :3]).all(-1)
        if kind == 'DIFFUSE' and bad.any() and not getattr(self, '_nobump', False):
            # NaN texels: a Bump node over sliver faces (area ~0, e.g. exact boolean + bevel: membrane's scale3 pore
            # slab, 1872 texels on the pore rims, direct light only, spread by the bake margin) gives Cycles' bake a
            # NaN normal. Those texels come from the same bake with every Bump node bypassed (same seed: the noise
            # matches their neighbours'); the rest keeps the bump. What is still not finite becomes 0 (encode_irr).
            cut = []
            seen = set()

            def unbump(nt):
                for nd in nt.nodes:
                    if nd.bl_idname == 'ShaderNodeBump':
                        for lk in list(nd.outputs[0].links):
                            cut.append((nt, nd.outputs[0], lk.to_socket))
                            nt.links.remove(lk)
                    elif nd.bl_idname == 'ShaderNodeGroup' and nd.node_tree is not None and nd.node_tree.name not in seen:
                        seen.add(nd.node_tree.name)
                        unbump(nd.node_tree)
            for m in mats:
                unbump(m.node_tree)
            self._nobump = True
            try:
                img2 = self.image(img.name + '_nb', w, h)
                px2 = self.bake(objs, img2, kind, passes, samples, margin) if cut else px
                bpy.data.images.remove(img2)
            finally:
                self._nobump = False
                for nt, a, b in cut:
                    nt.links.new(a, b)
            px[bad] = px2[bad]
            self.log('    %d non-finite texels (%d Bump links): re-baked without Bump, %d left' % (
                int(bad.sum()), len(cut), int((~np.isfinite(px[..., :3]).all(-1)).sum())))
        return px

    def white_material(self):
        m = bpy.data.materials.new('__rt_white')
        m.use_nodes = True
        nt = m.node_tree
        for n in list(nt.nodes):
            nt.nodes.remove(n)
        o = nt.nodes.new('ShaderNodeOutputMaterial')
        d = nt.nodes.new('ShaderNodeBsdfDiffuse')
        d.inputs['Color'].default_value = (1, 1, 1, 1)
        nt.links.new(d.outputs[0], o.inputs[0])
        self.tmp_mats.append(m)
        return m


def join(objs):
    """Join objects (grouped by ray-visibility flags) into as few objects as possible: Cycles bakes one object at a
    time (a scene sync each), so 800 objects = 800 syncs; joined it is one."""
    groups = {}
    for o in objs:
        # (and by light-linking membership, cfg 'linking': see link_like)
        groups.setdefault(tuple(getattr(o, k) for k in VIS) + (o.get('_rt_link', ''),), []).append(o)
    out = []
    for lst in groups.values():
        bpy.ops.object.select_all(action='DESELECT')
        for o in lst:
            o.select_set(True)
        bpy.context.view_layer.objects.active = lst[0]
        if len(lst) > 1:
            bpy.ops.object.join()
        out.append(bpy.context.view_layer.objects.active)
    return out


def link_like(src, dst, lights):
    """cfg 'linking' (membrane wind: rims EXCLUDE the flanges, a fill INCLUDEs only them): Cycles applies light linking
    by membership of the lights' receiver / blocker collections, which the bake copies would not have. Put `dst` into
    every such collection `src` is in, with the same state; returns the membership signature (join keeps it apart)."""
    sig = set()
    for lt in lights:
        for kind in ('receiver_collection', 'blocker_collection'):
            rc = getattr(lt.light_linking, kind, None)
            if rc is None:
                continue
            members = list(rc.objects)
            if src not in members or dst in members:          # (several lights may share one collection)
                continue
            st = rc.collection_objects[members.index(src)].light_linking.link_state
            rc.objects.link(dst)
            rc.collection_objects[len(rc.objects) - 1].light_linking.link_state = st
            sig.add((rc.name, st))
    return repr(sorted(sig))


# =============================================================================================== main
# results of this export run, per shot: config 'reuse' {shot: other shot} lets a shot that shows the same models under
# the same rig (membrane intro / module / module2, lincotech ext / ext2) use the other shot's lightmap, AO, layers and
# catcher shadows; its meshes then get the same lightmap UVs, so the exporter's share_meshes writes them once
_DONE = {}


def bake_shot(Q, shot, a, b, cfg, out_dir, blob, log):
    """Build `shot`, bake its lighting, write the images, return {'uvs': {object name: (n_loops, 2) lightmap UVs
    (u, 1 - v: top-first texture rows)}, 'json': the shot's 'light' entry for bake.json}."""
    key = (out_dir, shot)
    if key in _DONE:                       # baked earlier in this run (as another shot's 'reuse' source)
        return _DONE[key]
    L = dict(cfg.get('light') or {})
    src = L.get('reuse', {}).get(shot)
    if src:
        if (out_dir, src) not in _DONE:
            sa, sb = [(x[1], x[2]) for x in Q.TIMELINE if x[0] == src][0]
            log('  [light] %s reuses the lightmap of %s: baking %s first' % (shot, src, src))
            bake_shot(Q, src, sa, sb, cfg, out_dir, blob, log)
        R = _DONE[(out_dir, src)]
    else:
        R = None
    out = _bake_shot(Q, shot, a, b, cfg, out_dir, blob, log, R)
    _DONE[key] = out
    return out


def _bake_shot(Q, shot, a, b, cfg, out_dir, blob, log, R=None):
    T0 = time.time()
    L = dict(cfg.get('light') or {})
    frames = L.get('frames', {})
    fb = float(frames.get(shot, (a + b) / 2.0))
    size = int(L.get('sizes', {}).get(shot, L.get('size', 2048)))
    samples = int(L.get('samples', 512))
    still_need = float(L.get('still', 0.5))
    force_static = set(L.get('static', {}).get(shot, []))
    force_mover = set(L.get('mover', {}).get(shot, []))
    no_lm = set(L.get('no_lightmap', {}).get(shot, []))
    procedural = set(cfg.get('procedural', {}).get(shot, []))
    lm_dir = os.path.join(out_dir, 'lm')
    os.makedirs(lm_dir, exist_ok=True)

    S = Q.Scene([shot])
    sh = S.shots[shot]
    scn = bpy.context.scene
    vl = bpy.context.view_layer
    coll = bpy.data.collections['SHOT_' + shot]
    objs = list(coll.all_objects)
    gpu_setup(scn, log)
    S.activate(shot, int(math.floor(a)))

    def pose(t):
        scn.frame_current = int(math.floor(t))
        sh.apply(float(t) if abs(t - round(t)) > 1e-9 else int(round(t)))
        vl.update()

    # ------------------------------------------------------------ coarse pass: what moves, what lights change
    step = float(L.get('probe_step', 1.0))
    ts = list(np.arange(a, b + 1e-6, step))
    if fb not in ts:
        ts.append(fb)
    ts.sort()
    meshes = [o for o in objs if o.type == 'MESH']
    lights = [o for o in objs if o.type == 'LIGHT']
    rec_m = {o.name: [] for o in meshes}
    rec_v = {o.name: [] for o in meshes}
    rec_l = {o.name: [] for o in lights}
    rec_lm = {o.name: [] for o in lights}
    rec_bb = {o.name: [] for o in meshes}
    rec_px = {o.name: 0.0 for o in meshes}
    rec_geo = {o.name: [] for o in meshes}
    # what the objects render with (rendered_mats; lit as soon as one rendered material is, at a sample where the
    # object is rendered or at the bake frame) and instancers: GN Instance on Points (realised or not) or anything with
    # instances in the depsgraph; their rendered bbox per sample (geo_bbox) for the volume
    lit_memo = {}
    rec_lit = {o.name: False for o in meshes}
    rec_inst = {o.name for o in meshes if any(md.type == 'NODES' and md.node_group is not None and any(
        n.bl_idname == 'GeometryNodeInstanceOnPoints' for n in md.node_group.nodes) for md in o.modifiers)}
    rec_gb = {o.name: [] for o in meshes}
    for t in ts:
        pose(t)
        dg = bpy.context.evaluated_depsgraph_get()
        inst = instance_info(dg)
        rec_inst |= {o.name for o in meshes if o.name in inst}
        for o in meshes:
            if not rec_lit[o.name] and (not o.hide_render or t == fb):
                rec_lit[o.name] = any(mat_is_lit(m, lit_memo) for m in rendered_mats(o, dg, inst))
            rec_gb[o.name].append(geo_bbox(o, dg, inst) if o.name in rec_inst else None)
            rec_m[o.name].append(o.matrix_world.copy())
            rec_v[o.name].append(not o.hide_render)
            lo, hi = world_bbox(o)
            rec_bb[o.name].append((lo, hi))
            if not o.hide_render and o.visible_camera:
                pts = [project(sh.cam, scn, Vector((x, y, z))) for x in (lo.x, hi.x) for y in (lo.y, hi.y) for z in (lo.z, hi.z)]
                pts = [p for p in pts if p is not None]
                if pts:
                    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                    on = not (max(xs) < 0 or min(xs) > 1200 or max(ys) < 0 or min(ys) > 900)
                    if on:
                        diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
                        wd = max((hi - lo).length, 1e-9)
                        rec_px[o.name] = max(rec_px[o.name], diag / wd)
            ev = o.evaluated_get(dg)
            try:
                me = ev.data
                n = len(me.vertices)
                co = np.empty(n * 3, np.float32)
                me.vertices.foreach_get('co', co)
                sig = (n, round(float(co.sum()), 4) if n else 0.0, me.name)
                e = inst.get(o.name)
                if e is not None and e['lo'] is not None:        # instances move without the mesh changing
                    sig += tuple(round(float(x), 4) for x in tuple(e['lo']) + tuple(e['hi']))
                rec_geo[o.name].append(sig)
            except Exception:  # noqa
                rec_geo[o.name].append(None)
        for o in lights:
            rec_l[o.name].append(light_state(o))
            rec_lm[o.name].append(o.matrix_world.copy())
    kb = ts.index(fb)
    nts = len(ts)

    # instancers (GN point clouds, depsgraph instances): drawn as runtime instances of their prototype, never
    # lightmapped; lit ones are lit by the volume. One that stands still (points and object, like a 'lm' object) still
    # casts its shadows into the lightmap / catcher bakes ('cast'), not into the volume's (it would shade its own probes)
    cls = {}
    for o in meshes:
        nm = o.name
        lo, hi = rec_bb[nm][kb]
        sz = max((hi - lo).length, 1e-6)
        still = sum(1 for m in rec_m[nm] if mat_close(m, rec_m[nm][kb], sz)) / nts
        vis_frac = sum(rec_v[nm]) / nts
        geos = [g for g in rec_geo[nm] if g is not None]
        dyn = len(set(geos)) > 1
        lit = rec_lit[nm]
        is_inst = nm in rec_inst
        kind = 'unlit'
        if o.is_shadow_catcher:
            kind = 'catcher'
        elif not lit:
            kind = 'unlit'
        elif nm in procedural or dyn or is_inst:
            kind = 'vol'
        elif nm in force_mover:
            kind = 'vol'
        elif nm in force_static or still >= still_need:
            kind = 'lm'
        else:
            kind = 'vol'
        if kind == 'lm' and (not o.visible_camera or nm in no_lm or not any(rec_v[nm]) or rec_px[nm] <= 0):
            kind = 'vol' if (o.visible_camera and any(rec_v[nm]) and nm not in no_lm) else 'none'
        # cast: keeps its shadows / bounces in the bake (movers and short-lived objects cast nothing: frozen in place;
        # an unlit object casts unless cfg 'mover' names it, e.g. an emissive part that slides through the shot; cfg
        # 'static' on an instancer: it casts at its bake-frame pose even though its points move)
        cast = (kind not in ('vol', 'lm') and not (kind == 'unlit' and nm in force_mover)) or (
            kind == 'lm' and vis_frac >= still_need) or (
            is_inst and nm not in procedural and nm not in force_mover and vis_frac >= still_need and
            (nm in force_static or (not dyn and still >= still_need)))
        cls[nm] = {'kind': kind, 'still': still, 'vis': vis_frac, 'px': rec_px[nm], 'dyn': dyn, 'lit': lit,
                   'inst': is_inst, 'cast': cast}
    counts = {}
    for c in cls.values():
        counts[c['kind']] = counts.get(c['kind'], 0) + 1
    log('  [light] %s: bake frame %g, %d samples over the shot: %s' % (
        shot, fb, nts, ', '.join('%s %d' % kv for kv in sorted(counts.items()))))
    # cfg 'reuse': an object lightmapped here but not in the source shot's lightmap is lit by the volume: a volume
    # object from here on, so the volume covers it and (like a mover) it casts nothing onto the probes (this was only
    # decided after the volume bake: membrane module2's flow tubes were outside its volume and shaded their own probes)
    n_moved = 0
    if R is not None:
        for nm, c in cls.items():
            if c['kind'] == 'lm' and nm not in R['uvs']:
                c['kind'], c['cast'] = 'vol', False
                n_moved += 1

    # animated lights: energy / colour / visibility / place changes -> groups with the same normalised curve
    # (cfg 'no_layer' {shot: [names]}: lights that stay in the base bake at their bake-frame state, e.g. a shadow
    # catcher's INCLUDE-linked contact-shadow spot, which lights nothing baked: its layer would be bake noise only)
    no_layer = set(L.get('no_layer', {}).get(shot, []))
    anim = []
    for o in lights:
        if o.name in no_layer:
            continue
        st = rec_l[o.name]
        en = np.array([s[0] for s in st])
        moved = any(not mat_close(m, rec_lm[o.name][kb], 0.1) for m in rec_lm[o.name])
        changes = (en.max() - en.min()) > 1e-6 * max(1.0, en.max()) or len(set(s[1] for s in st)) > 1 or moved
        if changes and en.max() > 0:
            anim.append((o, en))
    groups = []
    for o, en in anim:
        nrm = en / max(en.max(), 1e-12)
        for g in groups:
            if np.allclose(g['curve'], nrm, atol=0.02):
                g['lights'].append(o)
                break
        else:
            groups.append({'lights': [o], 'curve': nrm, 'emax': float(en.max())})
    if groups:
        log('  [light] animated light groups: %s' % '; '.join(','.join(o.name for o in g['lights']) for g in groups))

    # ------------------------------------------------------------ pose the bake frame
    pose(fb)
    dg = bpy.context.evaluated_depsgraph_get()
    baker = Baker(scn, log, samples)
    white = baker.white_material()
    orig_vis = {o.name: tuple(getattr(o, k) for k in VIS) for o in objs if o.type in ('MESH', 'CURVE', 'SURFACE', 'META', 'FONT')}
    orig_hide = {o.name: o.hide_render for o in objs}
    light_e = {o.name: (o.data.energy, o.hide_render) for o in lights}

    # cfg 'layer_isolate' (default off): light layers baked in isolation. iso_on(): every light that is not in a layer
    # group off and no world (returns False when the option is off); iso_off() restores them
    in_group = {o.name for g in groups for o in g['lights']}
    iso_keep = {}

    def iso_on():
        if not L.get('layer_isolate') or iso_keep:
            return bool(iso_keep)
        iso_keep['world'] = scn.world
        for o in lights:
            if o.name not in in_group:
                iso_keep[o.name] = o.data.energy
                o.data.energy = 0.0
        scn.world = None
        return True

    def iso_off():
        if not iso_keep:
            return
        scn.world = iso_keep.pop('world')
        for nm, e in iso_keep.items():
            bpy.data.objects[nm].data.energy = e
        iso_keep.clear()

    # movers and short-lived objects: no shadows / bounces in the bake (they would freeze in place)
    for o in meshes:
        if not cls[o.name]['cast']:
            set_vis(o, visible_shadow=False, visible_diffuse=False, visible_glossy=False, visible_transmission=False)

    # copies of the lightmapped objects: evaluated meshes (modifiers applied), single user, own UV map 'rtLM'
    lm_objs = [o for o in meshes if cls[o.name]['kind'] == 'lm'] if R is None else []
    copies = []
    for o in lm_objs:
        ev = o.evaluated_get(dg)
        me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
        if len(me.polygons) == 0:
            bpy.data.meshes.remove(me)
            cls[o.name]['kind'] = 'none'
            continue
        # the materials it renders with: the evaluated slots (object-linked ones resolved, GN Set Material included;
        # .original: the evaluated slots hold the depsgraph's copies)
        for i, s in enumerate(ev.material_slots):
            m = s.material.original if s.material is not None else None
            if i < len(me.materials):
                me.materials[i] = m
            else:
                me.materials.append(m)
        if len(me.materials) == 0:
            me.materials.append(white)
        for i in range(len(me.materials)):
            if me.materials[i] is None:
                me.materials[i] = white
        c = bpy.data.objects.new(o.name + '__rtlm', me)
        c.matrix_world = o.matrix_world.copy()
        for k in o.keys():
            try:
                c[k] = o[k]
            except Exception:  # noqa
                pass
        for k, v in zip(VIS, orig_vis[o.name]):
            setattr(c, k, getattr(o, k) if k != 'visible_camera' else v)
        scn.collection.objects.link(c)
        if L.get('linking'):
            c['_rt_link'] = link_like(o, c, lights)
        copies.append((o, c))
    for o, _ in copies:
        o.hide_render = True
    vl.update()

    out = {'uvs': {}, 'json': {'frame': fb}}
    J = out['json']
    bake_objs = []
    if copies:
        # ---- lightmap UVs: world-space size x importance (screen density), smart project, one shared pack
        px = np.array([max(cls[o.name]['px'], 1e-6) for o, _ in copies])
        med = float(np.median(px))
        imp = np.clip((px / med) ** 0.5, 0.35, 3.0)
        # no diffuse closure (polished metal, glass): only AO is stored for it, at a third of the density
        imp = imp * np.array([1.0 if obj_has_diffuse(c) else 0.35 for _, c in copies])
        mw_keep = []
        for (o, c), s in zip(copies, imp):
            mw = c.matrix_world.copy()
            mw_keep.append(mw)
            me = c.data
            me.transform(mw)
            cen = sum((v.co for v in me.vertices), Vector()) / max(1, len(me.vertices))
            me.transform(Matrix.Translation(cen) @ Matrix.Scale(float(s), 4) @ Matrix.Translation(-cen))
            c.matrix_world = Matrix.Identity(4)
            uv = me.uv_layers.new(name='rtLM')
            me.uv_layers.active = uv
        bpy.ops.object.select_all(action='DESELECT')
        for _, c in copies:
            c.select_set(True)
        vl.objects.active = copies[0][1]
        t = time.time()
        bpy.ops.object.mode_set(mode='EDIT')
        bpy.ops.mesh.select_all(action='SELECT')
        bpy.ops.uv.smart_project(angle_limit=1.15, island_margin=0.0, area_weight=0.0, correct_aspect=True,
                                 scale_to_bounds=False)
        bpy.ops.uv.average_islands_scale()
        margin = float(L.get('margin_px', 5)) / size
        bpy.ops.uv.pack_islands(udim_source='CLOSEST_UDIM', rotate=True, margin_method='FRACTION', margin=margin,
                                shape_method=L.get('pack_shape', 'CONVEX'))
        bpy.ops.object.mode_set(mode='OBJECT')
        log('    lightmap UVs for %d objects in %.1fs' % (len(copies), time.time() - t))
        for (o, c), s, mw in zip(copies, imp, mw_keep):
            me = c.data
            cen = sum((v.co for v in me.vertices), Vector()) / max(1, len(me.vertices))
            me.transform(Matrix.Translation(cen) @ Matrix.Scale(1.0 / float(s), 4) @ Matrix.Translation(-cen))
            me.transform(mw.inverted_safe())
            c.matrix_world = mw
            n = len(me.loops)
            uvs = np.empty(n * 2, np.float32)
            me.uv_layers['rtLM'].data.foreach_get('uv', uvs)
            uvs = uvs.reshape(n, 2)
            uvs[:, 1] = 1.0 - uvs[:, 1]
            out['uvs'][o.name] = uvs
            # the bake uses the active UV map; the materials keep reading their own (active_render) maps
            me.uv_layers.active = me.uv_layers['rtLM']
        vl.update()
        bake_objs = join([c for _, c in copies])

        # ---- base irradiance (animated lights off)
        for g in groups:
            for o in g['lights']:
                o.data.energy = 0.0
        bk_mats = set(s_.material for c in bake_objs for s_ in c.material_slots if s_.material is not None)
        undo_floor = diffuse_floor(bk_mats, float(L.get('diffuse_floor', 0.01)))
        img = baker.image('rtLM_' + shot, size, size)
        base = baker.bake(bake_objs, img)[..., :3]
        img = baker.image('rtLMcov_' + shot, size, size)
        cover = np.abs(baker.bake(bake_objs, img, kind='POSITION', passes=('NONE',), samples=1)[..., :3]).max(-1) > 0
        # cfg 'k_pct' (number or {shot: percentile}, default 50): a higher percentile where most of the atlas is
        # unlit hidden faces (stacked slabs touching), so the visible lit faces keep their precision
        kp = L.get('k_pct', 50.0)
        k = robust_k(base[cover], float(kp.get(shot, 50.0) if isinstance(kp, dict) else kp))
        base_d = dilate(base, cover, 8)
        J['lm'] = {'size': size, 'k': k, 'file': 'lm/%s.webp' % shot, 'mfile': 'lm/%s-m.webp' % shot}
        b1 = save_webp(os.path.join(lm_dir, '%s.webp' % shot), encode_irr(base_d, k), quality=webp_q(L, 'lm', 90))
        b2 = save_webp(os.path.join(lm_dir, '%s-m.webp' % shot), encode_irr(downsample(base_d, 2), k), quality=webp_q(L, 'm', 88))
        cv = base[cover].mean(-1) if cover.any() else np.zeros(1)
        nbad = int((~np.isfinite(cv)).sum())             # (written as 0; the stats are over the finite texels)
        cv = cv[np.isfinite(cv)] if nbad < cv.size else np.zeros(1)
        log('    lightmap %s: k %.4g, %.0f %% covered, irradiance p10/50/90/max %.3g %.3g %.3g %.3g, dark %.0f %%, %d + %d bytes%s' % (
            shot, k, 100 * cover.mean(), np.percentile(cv, 10), np.percentile(cv, 50), np.percentile(cv, 90), cv.max(),
            100 * float((cv <= cv.max() * 1e-3).mean()), b1, b2, ', WARN %d non-finite texels' % nbad if nbad else ''))

        # ---- light layers (difference to the base, at each group's peak energy)
        J['layers'] = []
        # cfg 'layer_isolate': each layer baked with only its own lights on (other lights and the world off) minus an
        # emission-only bake: the same light by linearity, but its noise scales with the layer's own light instead of
        # the whole base lighting's (a weak layer, e.g. a plasma glow, was mostly base noise)
        emis = None
        if groups and iso_on():
            emis = baker.bake(bake_objs, baker.image('rtLM_%s_e' % shot, size // 2, size // 2),
                              samples=max(128, samples // 2))[..., :3]
        for gi, g in enumerate(groups):
            for o in g['lights']:
                ex = [x for x in anim if x[0] is o][0][1]
                o.data.energy = float(ex.max())
                o.hide_render = False
            img = baker.image('rtLM_%s_l%d' % (shot, gi), size // 2, size // 2)
            lay = baker.bake(bake_objs, img, samples=samples)[..., :3]
            if emis is not None:
                lay = np.maximum(lay - emis, 0.0)
            else:
                lay = np.maximum(lay - downsample(base, 2) if lay.shape != base.shape else lay - base, 0.0)
            for o in g['lights']:
                o.data.energy = 0.0
            cov2 = downsample(cover.astype(np.float32), 2) > 0
            lay = dilate(lay, cov2, 6)
            kl = robust_k(lay[cov2])
            fn = 'lm/%s-l%d.webp' % (shot, gi)
            save_webp(os.path.join(out_dir, fn), encode_irr(lay, kl), quality=webp_q(L, 'layer', 88))
            J['layers'].append({'lights': [o.name for o in g['lights']], 'emax': g['emax'], 'k': kl, 'file': fn})
            log('    layer %d (%s): k %.4g' % (gi, ','.join(o.name for o in g['lights']), kl))
        iso_off()
        undo_floor()
        for g in groups:
            for o in g['lights']:
                o.data.energy, o.hide_render = light_e[o.name]

        # ---- ambient occlusion (specular occlusion of the reflections)
        ao_d = L.get('ao_dist', 0.0)
        ao_d = float(ao_d.get(shot, 0.0) if isinstance(ao_d, dict) else ao_d or 0.0)
        if not ao_d:
            lo = Vector((1e9, 1e9, 1e9))
            hi = Vector((-1e9, -1e9, -1e9))
            for o, _ in copies:
                l2, h2 = rec_bb[o.name][kb]
                lo = Vector((min(lo.x, l2.x), min(lo.y, l2.y), min(lo.z, l2.z)))
                hi = Vector((max(hi.x, h2.x), max(hi.y, h2.y), max(hi.z, h2.z)))
            ao_d = 0.08 * (hi - lo).length
        scn.world.light_settings.distance = ao_d
        img = baker.image('rtAO_' + shot, size // 2, size // 2)
        ao = baker.bake(bake_objs, img, kind='AO', passes=('NONE',), samples=128)[..., 0]
        cov2 = downsample(cover.astype(np.float32), 2) > 0
        ao = dilate(ao, cov2, 6)
        J['ao'] = {'file': 'lm/%s-ao.webp' % shot, 'dist': ao_d}
        save_webp(os.path.join(lm_dir, '%s-ao.webp' % shot), ao, quality=webp_q(L, 'ao', 85))
        for c in bake_objs:
            c.hide_render = True
    else:
        log('  [light] %s: nothing to lightmap' % shot)

    # ------------------------------------------------------------ shadow catcher
    cats = [o for o in meshes if cls[o.name]['kind'] == 'catcher' and not orig_hide.get(o.name)] if R is None else []
    if cats:
        J['catchers'] = {}
        csz = int(L.get('catcher_size', 1024))
        for cc in bake_objs:
            cc.hide_render = False
        for o in cats:
            me = o.data
            if me.users > 1:
                o.data = me = me.copy()
            mw = o.matrix_world
            P = np.array([(mw @ v.co)[:] for v in me.vertices])
            lo2, hi2 = P.min(0), P.max(0)
            # the texture covers the shadow casters' footprint (+ 100 % each way: the floor lights are large, the shadow
            # very soft), not the whole (often 18 m) floor; it fades to 0 over the outer 15 % so no edge shows
            fl = np.array([1e9, 1e9]); fh = np.array([-1e9, -1e9])
            # cfg 'catcher_cast' {shot: [names]} (default none): movers / procedural objects that still shadow the
            # catcher, at their bake-frame pose (a roll turning in place, a panel that stands still for most of the
            # shot); without it only the lightmapped objects cast the floor's contact shadow
            cast = [oo for oo in meshes if oo.name in set(L.get('catcher_cast', {}).get(shot, [])) and not oo.hide_render]
            for oo in meshes:
                c_ = cls[oo.name]
                if (not (c_['kind'] == 'lm' or (c_['inst'] and c_['kind'] == 'vol' and c_['cast'])) or
                        not oo.visible_shadow) and oo not in cast:
                    continue
                l3, h3 = (rec_gb[oo.name][kb] or rec_bb[oo.name][kb]) if c_['inst'] else rec_bb[oo.name][kb]
                fl = np.minimum(fl, [l3.x, l3.y]); fh = np.maximum(fh, [h3.x, h3.y])
            if fl[0] < fh[0]:
                c3, e3 = (fl + fh) / 2, (fh - fl) / 2 * float(L.get('catcher_margin', 2.0)) + 0.05 * max(fh - fl)
                lo2[:2] = np.maximum(lo2[:2], c3 - e3)
                hi2[:2] = np.minimum(hi2[:2], c3 + e3)
            ext = np.maximum(hi2 - lo2, 1e-6)
            uv = me.uv_layers.new(name='rtLM')
            me.uv_layers.active = uv
            n = len(me.loops)
            luv = np.zeros((n, 2), np.float32)
            for li, lp in enumerate(me.loops):
                co = P[lp.vertex_index]
                luv[li] = ((co[0] - lo2[0]) / ext[0], (co[1] - lo2[1]) / ext[1])
            uv.data.foreach_set('uv', luv.reshape(-1))
            keep_m = [s_.material for s_ in o.material_slots]
            keep_sc, keep_h2 = o.is_shadow_catcher, o.hide_render
            for i in range(len(o.material_slots)):
                o.material_slots[i].material = white
            if not o.material_slots:
                me.materials.append(white)
            o.is_shadow_catcher = False
            o.hide_render = False
            cast_keep = {oo.name: oo.visible_shadow for oo in cast}
            for oo in cast:
                oo.visible_shadow = True
            vl.update()
            imgA = baker.image('rtC_' + o.name, csz, csz)
            cs_ = max(1024, samples)
            A = blur(baker.bake([o], imgA, samples=cs_)[..., :3].mean(-1), 1.2)
            keep = {}
            for oo in scn.objects:
                if oo is o or not hasattr(oo, 'visible_shadow') or oo.type == 'LIGHT':
                    continue
                keep[oo.name] = oo.visible_shadow
                oo.visible_shadow = False
            imgB = baker.image('rtCB_' + o.name, csz, csz)
            B = blur(baker.bake([o], imgB, samples=cs_)[..., :3].mean(-1), 1.2)
            for nm, v in keep.items():
                bpy.data.objects[nm].visible_shadow = v
            for nm, v in cast_keep.items():
                bpy.data.objects[nm].visible_shadow = v
            shadow = np.clip(1.0 - A / np.maximum(B, 1e-9), 0.0, 1.0)
            shadow[B <= 1e-9] = 0.0
            ramp = np.clip(np.minimum(np.arange(csz), np.arange(csz)[::-1]) / (0.15 * csz), 0.0, 1.0)
            ramp = ramp * ramp * (3 - 2 * ramp)
            shadow *= ramp[:, None] * ramp[None, :]      # smooth to 0 at the edges (clamp-to-edge outside reads 0)
            fn = 'lm/%s-c%d.webp' % (shot, len(J['catchers']))
            save_webp(os.path.join(out_dir, fn), shadow, quality=webp_q(L, 'catcher', 88))
            J['catchers'][o.name] = {'file': fn}
            luv[:, 1] = 1.0 - luv[:, 1]
            out['uvs'][o.name] = luv
            log('    catcher %s: max shadow %.2f, mean %.3f' % (o.name, float(shadow.max()), float(shadow.mean())))
            for i, m in enumerate(keep_m):
                o.material_slots[i].material = m
            o.is_shadow_catcher, o.hide_render = keep_sc, keep_h2
            me.uv_layers.remove(me.uv_layers['rtLM'])
        for cc in bake_objs:
            cc.hide_render = True

    # ------------------------------------------------------------ irradiance volume (movers, rebuilt meshes, ...)
    # (an instancer that renders nothing in the whole bake, e.g. a point cloud scene.js fills at runtime, needs no volume
    # of its own: it is lit by the shot's volume if there is one, else by the environment's diffuse light)
    vol_objs = [o for o in meshes if cls[o.name]['kind'] == 'vol' and not (
        cls[o.name]['inst'] and not any(rec_gb[o.name]))]
    if vol_objs:
        for cc in bake_objs:
            cc.hide_render = False
        # still instancers cast into the lightmap and catcher bakes only, not onto the probes that light them
        for o in vol_objs:
            if cls[o.name]['cast']:
                set_vis(o, visible_shadow=False, visible_diffuse=False, visible_glossy=False, visible_transmission=False)
        vlo = Vector((1e9, 1e9, 1e9))
        vhi = Vector((-1e9, -1e9, -1e9))
        for o in vol_objs:
            for k2, bb in enumerate(rec_bb[o.name]):
                # (instancers: the bbox of what they render, without the hidden points; None = nothing rendered)
                l2, h2 = (rec_gb[o.name][k2] or (None, None)) if cls[o.name]['inst'] else bb
                if not rec_v[o.name][k2] or l2 is None:
                    continue
                vlo = Vector((min(vlo.x, l2.x), min(vlo.y, l2.y), min(vlo.z, l2.z)))
                vhi = Vector((max(vhi.x, h2.x), max(vhi.y, h2.y), max(vhi.z, h2.z)))
        if vlo.x > vhi.x:
            vlo, vhi = Vector((-1, -1, -1)), Vector((1, 1, 1))
        ext = vhi - vlo
        pad = 0.08 * max(ext.length, 1e-6)
        vlo -= Vector((pad, pad, pad))
        vhi += Vector((pad, pad, pad))
        ext = vhi - vlo
        # 'vol_res' / 'vol_max': a number or {shot: number} (shots not named: 20 / 6000)
        vr, vm = L.get('vol_res', 20), L.get('vol_max', 6000)
        nmax = int(vr.get(shot, 20) if isinstance(vr, dict) else vr)
        vmax = int(vm.get(shot, 6000) if isinstance(vm, dict) else vm)
        sp = max(ext.x, ext.y, ext.z) / (nmax - 1)
        dims = [max(2, min(nmax, int(math.ceil(e / sp)) + 1)) for e in ext]
        while dims[0] * dims[1] * dims[2] > vmax:
            sp *= 1.15
            dims = [max(2, min(nmax, int(math.ceil(e / sp)) + 1)) for e in ext]
        nx, ny, nz = dims
        cs = [ext[i] / (dims[i] - 1) for i in range(3)]
        npb = nx * ny * nz
        # probe cubes: one face = 4 x 4 texels (the bake reads the middle 2 x 2)
        cells = npb * 6
        side = int(math.ceil(math.sqrt(cells)))
        isz = side * 4
        verts, faces, uvl = [], [], []
        r = 0.02 * min(cs)
        dirs = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]
        centres = []
        for iz in range(nz):
            for iy in range(ny):
                for ix in range(nx):
                    p = Vector((vlo.x + ix * cs[0], vlo.y + iy * cs[1], vlo.z + iz * cs[2]))
                    centres.append(p)
                    pi = len(centres) - 1
                    for fi, d in enumerate(dirs):
                        dv = Vector(d)
                        # a face square: normal d, half size r, centred at p + d r
                        ax = Vector((0, 0, 1)) if abs(d[2]) < 0.5 else Vector((1, 0, 0))
                        u = dv.cross(ax).normalized()
                        v = dv.cross(u).normalized()
                        cc_ = p + dv * r
                        b0 = len(verts)
                        for su, sv in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
                            verts.append(cc_ + u * su * r + v * sv * r)
                        cell = pi * 6 + fi
                        cx, cy = cell % side, cell // side
                        u0, v0 = (cx * 4 + 1) / isz, (cy * 4 + 1) / isz
                        u1, v1 = (cx * 4 + 3) / isz, (cy * 4 + 3) / isz
                        f = [b0, b0 + 1, b0 + 2, b0 + 3]
                        # winding so the face normal is +d
                        e1 = verts[b0 + 1] - verts[b0]
                        e2 = verts[b0 + 2] - verts[b0]
                        if e1.cross(e2).dot(dv) < 0:
                            f = [b0, b0 + 3, b0 + 2, b0 + 1]
                            uvl.append([(u0, v0), (u0, v1), (u1, v1), (u1, v0)])
                        else:
                            uvl.append([(u0, v0), (u1, v0), (u1, v1), (u0, v1)])
                        faces.append(f)
        me = bpy.data.meshes.new('__rt_probes')
        me.from_pydata([tuple(v) for v in verts], [], faces)
        uv = me.uv_layers.new(name='rtLM')
        for fi, poly in enumerate(me.polygons):
            for k2, li in enumerate(poly.loop_indices):
                uv.data[li].uv = uvl[fi][k2]
        me.materials.append(white)
        po = bpy.data.objects.new('__rt_probes', me)
        scn.collection.objects.link(po)
        set_vis(po, visible_camera=False, visible_diffuse=False, visible_glossy=False, visible_transmission=False,
                visible_volume_scatter=False, visible_shadow=False)
        vl.update()

        def read_cells(px):
            px = px[::-1]                              # back to Blender rows (v up) for the cell maths
            outv = np.zeros((npb, 6, px.shape[2]), np.float32)
            for cell in range(cells):
                cx, cy = cell % side, cell // side
                blk = px[cy * 4 + 1:cy * 4 + 3, cx * 4 + 1:cx * 4 + 3]
                outv[cell // 6, cell % 6] = blk.reshape(-1, px.shape[2]).mean(0)
            return outv
        for g in groups:
            for o in g['lights']:
                o.data.energy = 0.0
        img = baker.image('rtVOL_' + shot, isz, isz)
        base_v = read_cells(baker.bake([po], img, margin=0))[..., :3]
        lay_v = []
        ref_v = base_v
        if groups and iso_on():         # cfg 'layer_isolate' (see the lightmap layers)
            ref_v = read_cells(baker.bake([po], baker.image('rtVOLe_' + shot, isz, isz), margin=0,
                                          samples=max(128, samples // 2)))[..., :3]
        for gi, g in enumerate(groups):
            for o in g['lights']:
                ex = [x for x in anim if x[0] is o][0][1]
                o.data.energy = float(ex.max())
                o.hide_render = False
            img = baker.image('rtVOLl_%s_%d' % (shot, gi), isz, isz)
            lv = read_cells(baker.bake([po], img, margin=0, samples=max(128, samples // 2)))[..., :3]
            lay_v.append(np.maximum(lv - ref_v, 0.0))
            for o in g['lights']:
                o.data.energy = 0.0
        iso_off()
        for g in groups:
            for o in g['lights']:
                o.data.energy, o.hide_render = light_e[o.name]
        scn.world.light_settings.distance = float(J.get('ao', {}).get('dist', 0.0)) or 3.0 * max(cs)
        img = baker.image('rtVOLao_' + shot, isz, isz)
        ao_v = read_cells(baker.bake([po], img, kind='AO', passes=('NONE',), samples=128, margin=0))[..., 0].mean(1)
        # probes buried in geometry (all faces dark and closed in): filled from their open neighbours
        tot = base_v.sum(axis=(1, 2)) + (sum(l.sum(axis=(1, 2)) for l in lay_v) if lay_v else 0)
        bad = (ao_v < 0.05) & (tot < 1e-6)
        grid_ok = ~bad.reshape(nz, ny, nx)
        def fill(arr):
            a3 = arr.reshape(nz, ny, nx, -1).copy()
            ok = grid_ok.copy()
            for _ in range(max(nx, ny, nz)):
                if ok.all():
                    break
                acc = np.zeros_like(a3)
                cnt = np.zeros(ok.shape, np.float32)
                for ax_ in range(3):
                    for s_ in (-1, 1):
                        sm = np.roll(ok, s_, ax_)
                        acc += np.roll(a3, s_, ax_) * sm[..., None]
                        cnt += sm
                new = (~ok) & (cnt > 0)
                a3[new] = acc[new] / cnt[new][:, None]
                ok = ok | new
            return a3.reshape(arr.shape)
        if bad.any():
            base_v = fill(base_v.reshape(npb, -1)).reshape(base_v.shape)
            lay_v = [fill(l.reshape(npb, -1)).reshape(l.shape) for l in lay_v]
            ao_v = fill(ao_v.reshape(npb, 1)).reshape(-1)
        data = np.concatenate([base_v[None]] + [l[None] for l in lay_v], 0)        # (1 + K, npb, 6, 3)
        J['vol'] = {'min': list(vlo), 'max': list(vhi), 'dims': [nx, ny, nz], 'layers': len(lay_v),
                    'data': blob.add(data.reshape(-1).astype(np.float16), np.float16),
                    'ao': blob.add(np.clip(ao_v, 0, 1).astype(np.float16), np.float16)}
        log('    volume %dx%dx%d (%d probes, %d buried) for %d objects' % (nx, ny, nz, npb, int(bad.sum()), len(vol_objs)))
        bpy.data.objects.remove(po)
        for cc in bake_objs:
            cc.hide_render = True

    # ------------------------------------------------------------ environment (what glossy rays see)
    # animated lights are left out of the reflections (they would show at every frame), except the ones the config
    # names for this shot ('env_include': lights that are on for most of the shot, e.g. a vision ring light over a
    # glossy board), which are captured at their bake-frame energy
    env_inc = set(L.get('env_include', {}).get(shot, []))
    for g in groups:
        for o in g['lights']:
            if o.name not in env_inc:
                o.data.energy = 0.0
    if L.get('env'):            # only for scene.js bakedSpec 'env' (the 360 deg capture as the reflections)
        J['env'] = capture_env(scn, sh, objs, lights, coll, [o for o, _ in copies] or meshes, rec_bb, kb, out_dir,
                               shot, L, log)
    for g in groups:
        for o in g['lights']:
            o.data.energy, o.hide_render = light_e[o.name]

    # ------------------------------------------------------------ objects
    if R is not None:
        # the source shot's images and UVs; an object lightmapped here but not there is lit by the volume
        RJ = R['json']
        for k in ('lm', 'ao', 'layers', 'catchers'):
            if k in RJ:
                J[k] = RJ[k]
        J['reuse'] = L['reuse'][shot]
        n_lm, n_vol = 0, n_moved
        for nm, c in cls.items():
            if c['kind'] == 'lm':
                if nm in R['uvs']:
                    out['uvs'][nm] = R['uvs'][nm]
                    n_lm += 1
                else:
                    c['kind'] = 'vol'
                    n_vol += 1
            elif c['kind'] == 'catcher' and nm in R['uvs']:
                out['uvs'][nm] = R['uvs'][nm]
        log('  [light] %s: %d objects use the lightmap of %s, %d moved to the volume' % (shot, n_lm, L['reuse'][shot], n_vol))
    J['objects'] = {nm: c['kind'] for nm, c in cls.items() if c['kind'] in ('lm', 'vol')}
    log('  [light] %s done in %.1fs' % (shot, time.time() - T0))
    return out


def capture_env(scn, sh, objs, lights, coll, subject, rec_bb, kb, out_dir, shot, L, log):
    """Equirect capture of the world (as glossy rays see it) and the lights (as emitters where they are visible to
    glossy rays), from the middle of the shot's subject; resampled into three.js' equirect convention."""
    t = time.time()
    keep_h = {o.name: o.hide_render for o in scn.objects}
    keep_cam = {o.name: o.visible_camera for o in lights}
    for o in scn.objects:
        if o.type not in ('LIGHT', 'CAMERA', 'EMPTY'):
            o.hide_render = True
    for o in lights:
        rc = o.light_linking.receiver_collection
        helper = False
        if rc is not None and len(rc.collection_objects):
            states = [co.light_linking.link_state for co in rc.collection_objects]
            helper = all(s == 'INCLUDE' for s in states)
        o.visible_camera = bool(o.visible_glossy) and not helper
    w = scn.world
    wl = []
    if w is not None and w.use_nodes:
        nt = w.node_tree
        for lk in list(nt.links):
            if lk.from_node.bl_idname == 'ShaderNodeLightPath' and lk.from_socket.name == 'Is Glossy Ray':
                wl.append((lk.to_socket, lk.from_socket))
                to = lk.to_socket
                nt.links.remove(lk)
                try:
                    to.default_value = 1.0
                except Exception:  # noqa
                    pass
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    for o in subject:
        if o.name not in rec_bb:
            continue
        l2, h2 = rec_bb[o.name][kb]
        lo = Vector((min(lo.x, l2.x), min(lo.y, l2.y), min(lo.z, l2.z)))
        hi = Vector((max(hi.x, h2.x), max(hi.y, h2.y), max(hi.z, h2.z)))
    ctr = (lo + hi) / 2 if lo.x < hi.x else Vector((0, 0, 0))
    # cfg 'env_centre' {shot: (x, y, z)}: where a shot with nothing lightmapped (subject = every mesh, hidden instancer
    # prototypes and the shadow catcher's floor included) is captured from
    if shot in L.get('env_centre', {}):
        ctr = Vector(L['env_centre'][shot])
    cam = bpy.data.cameras.new('__rt_pano')
    cam.type = 'PANO'
    cam.panorama_type = 'EQUIRECTANGULAR'
    cam.clip_start = 1e-4
    cam.clip_end = 1e7
    co = bpy.data.objects.new('__rt_pano', cam)
    scn.collection.objects.link(co)
    co.location = ctr
    co.rotation_euler = (math.pi / 2, 0, -math.pi / 2)        # +X at the centre, Z up (tested)
    keep = (scn.camera, scn.render.resolution_x, scn.render.resolution_y, scn.render.resolution_percentage,
            scn.render.film_transparent, scn.cycles.samples, scn.cycles.use_denoising, scn.view_settings.view_transform,
            scn.view_settings.look, scn.view_settings.exposure, scn.render.filepath,
            scn.render.image_settings.file_format, scn.render.image_settings.color_depth)
    W, H = int(L.get('env_w', 512)), int(L.get('env_w', 512)) // 2
    scn.camera = co
    scn.render.resolution_x, scn.render.resolution_y, scn.render.resolution_percentage = W, H, 100
    scn.render.film_transparent = False
    scn.cycles.samples = int(L.get('env_samples', 256))
    scn.cycles.use_denoising = False
    scn.view_settings.view_transform = 'Standard'
    scn.view_settings.look = 'None'
    scn.view_settings.exposure = 0.0
    tmp = os.path.join(out_dir, 'lm', '__env_%s.exr' % shot)
    scn.render.image_settings.file_format = 'OPEN_EXR'
    scn.render.image_settings.color_depth = '32'
    scn.render.filepath = tmp
    bpy.ops.render.render(write_still=True)
    img = bpy.data.images.load(tmp)
    px = np.empty(W * H * 4, np.float32)
    img.pixels.foreach_get(px)
    src = px.reshape(H, W, 4)[::-1, :, :3]                    # top row first
    bpy.data.images.remove(img)
    try:
        os.remove(tmp)
    except OSError:
        pass
    # three.js equirect texel (u3, v3), v3 = 0 at the first data row (DataTexture, flipY false):
    #   d = (cos(lat) cos(lon), sin(lat), cos(lat) sin(lon)) in Blender axes, lon = (u3 - 0.5) 2 pi, lat = (v3 - 0.5) pi
    # Cycles capture above: u = 0.5 - atan2(d.y, d.x) / 2 pi, v_top = 0.5 - asin(d.z) / pi
    OW, OH = W // 2, H // 2
    u3 = (np.arange(OW) + 0.5) / OW
    v3 = (np.arange(OH) + 0.5) / OH
    lon = (u3[None, :] - 0.5) * 2 * math.pi
    lat = (v3[:, None] - 0.5) * math.pi
    dx = np.cos(lat) * np.cos(lon)
    dy = np.sin(lat) * np.ones_like(lon)
    dz = np.cos(lat) * np.sin(lon)
    # (dx, dy, dz) are Blender axes (x, y, z) as three reads them
    bu = (0.5 - np.arctan2(dy, dx) / (2 * math.pi)) % 1.0
    bv = 0.5 - np.arcsin(np.clip(dz, -1, 1)) / math.pi
    # box-filtered resample (the target is half size): average 4 bilinear taps
    def sample(u, v):
        x = u * W - 0.5
        y = v * H - 0.5
        x0 = np.floor(x).astype(int)
        y0 = np.floor(y).astype(int)
        fx = (x - x0)[..., None]
        fy = (y - y0)[..., None]
        x0m, x1m = x0 % W, (x0 + 1) % W
        y0c, y1c = np.clip(y0, 0, H - 1), np.clip(y0 + 1, 0, H - 1)
        return ((src[y0c, x0m] * (1 - fx) + src[y0c, x1m] * fx) * (1 - fy) +
                (src[y1c, x0m] * (1 - fx) + src[y1c, x1m] * fx) * fy)
    acc = np.zeros((OH, OW, 3), np.float32)
    for ox, oy in ((-0.25, -0.25), (0.25, -0.25), (-0.25, 0.25), (0.25, 0.25)):
        acc += sample((bu + ox / W) % 1.0, np.clip(bv + oy / H, 0, 1))
    env = acc / 4.0
    e = (np.log2(np.maximum(env, 0) + 2.0 ** ENV_LO) - ENV_LO) / (ENV_HI - ENV_LO)
    fn = 'lm/%s-env.webp' % shot
    nb = save_webp(os.path.join(out_dir, fn), e, lossless=True)
    # restore
    (scn.camera, scn.render.resolution_x, scn.render.resolution_y, scn.render.resolution_percentage,
     scn.render.film_transparent, scn.cycles.samples, scn.cycles.use_denoising, scn.view_settings.view_transform,
     scn.view_settings.look, scn.view_settings.exposure, scn.render.filepath, scn.render.image_settings.file_format,
     scn.render.image_settings.color_depth) = keep
    for o in scn.objects:
        if o.name in keep_h:
            o.hide_render = keep_h[o.name]
    for o in lights:
        o.visible_camera = keep_cam[o.name]
    if w is not None and w.use_nodes:
        for to, fr in wl:
            w.node_tree.links.new(fr, to)
    bpy.data.objects.remove(co)
    log('    env %dx%d (max %.3g) %d bytes %.1fs' % (OW, OH, float(env.max()), nb, time.time() - t))
    return {'file': fn, 'w': OW, 'h': OH, 'lo': ENV_LO, 'hi': ENV_HI, 'centre': list(ctr)}
