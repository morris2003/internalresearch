"""Real-time export of a procedural hero scene (shared by the four company scenes).

Builds every shot of a scene with the scene's OWN code (scene.Scene / shot.apply(f)) and writes, for the WebGL
player in company/shared/rt/rt-player.js:

    scene.glb   geometry once per shot (one glTF scene per shot, root node SHOT_<name>; evaluated meshes with the
                modifiers applied, object / material names kept in extras; empties, lights and cameras as plain
                nodes with the scene's parent hierarchy; instancer prototypes and dynamic-mesh first states as
                extra meshes)
    bake.bin    per-sample tracks (local transforms, visibility, light energy / colour, camera lens, every
                material / node-group value the shot animates), dynamic meshes, point-instancer arrays
    bake.json   index: timeline, shots, objects, lights, materials (node graphs for the JS compiler), world,
                track table (offsets into bake.bin)

Sampling: every shot is posed at t = a, a + step, ... b (step per shot, default 0.25 frame) exactly as the
renderer poses it (shot.apply(t)); tracks keep only the samples linear interpolation needs (tolerance per kind),
so slow and constant values cost almost nothing.

The complete format (every key, units, ordering, interpolation, quantisation) is company/shared/rt/FORMAT.md
('Format rt-bake/1'); keep it in step with this file.

Usage (from the scene's export_rt.py):
    import rt_export
    rt_export.run(scene_dir, out_dir, config)
"""
import json
import math
import os
import struct
import sys
import time

import numpy as np

import bpy
from mathutils import Matrix

FMT = 'rt-bake/1'


# =============================================================================================== binary helpers
class Blob:
    """Concatenated typed arrays, 4-byte aligned; ref() returns [offset, count, dtype]."""

    def __init__(self):
        self.parts = []
        self.size = 0

    def add(self, arr, dtype):
        a = np.ascontiguousarray(np.asarray(arr, dtype=dtype))
        b = a.tobytes()
        off = self.size
        self.parts.append(b)
        self.size += len(b)
        pad = (-self.size) % 4
        if pad:
            self.parts.append(b'\0' * pad)
            self.size += pad
        return [off, int(a.size), {np.float32: 'f32', np.float16: 'f16', np.uint16: 'u16', np.uint32: 'u32',
                                   np.int16: 'i16', np.int8: 'i8', np.uint8: 'u8', np.int32: 'i32'}[dtype]]

    def bytes(self):
        return b''.join(self.parts)


class GlbWriter:
    def __init__(self):
        self.blob = Blob()
        self.views = []
        self.accessors = []
        self.meshes = []
        self.nodes = []
        self.scenes = []
        self.materials = []
        self.mat_index = {}
        self.quant = False
        self.images = []
        self.img_index = {}
        self.share = False          # config 'share_meshes': identical meshes written once for all shots
        self.mesh_keys = {}
        self.attr_u8 = False        # config 'attr_u8': _attr_* with every value in [0, 1] as normalized u8 VEC4
        self.view_keys = {}         # (sha1 of the bytes, byteStride, target) -> bufferView: identical data written once
        self.dedupe_pos = False     # config 'dedupe_pos': quantized positions share views like the other attributes
        self.json_f32 = False       # config 'json_f32': JSON floats written as their shortest float32 form
        self.prim_u16 = False       # config 'prim_u16' (True | 'split'): 16-bit indices for big meshes (_u16_parts)

    def _mesh_key(self, name, geo, extras, quant):
        import hashlib
        h = hashlib.sha1()
        h.update(repr((name, bool(quant), sorted((extras or {}).items()), list(geo['uvs'].keys()))).encode())
        for a in [geo['pos'], geo['nrm'], geo.get('gen')] + list(geo['uvs'].values()) + \
                [v for _, v in sorted((geo.get('attrs') or {}).items())]:
            h.update(b'|' if a is None else np.ascontiguousarray(a).tobytes())
        for mat, idx in geo['groups']:
            h.update(repr(mat).encode() + np.ascontiguousarray(idx).tobytes())
        return h.hexdigest()

    def image(self, img):
        """Embed a Blender image as PNG (rows top first, as glTF expects); returns the glTF texture index."""
        if img.name in self.img_index:
            return self.img_index[img.name]
        import io
        from PIL import Image as PILImage
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        px = px.reshape(h, w, 4)[::-1]                 # Blender stores the bottom row first
        buf = io.BytesIO()
        PILImage.fromarray(np.clip(px * 255.0 + 0.5, 0, 255).astype(np.uint8), 'RGBA').save(buf, 'PNG', optimize=True)
        b = buf.getvalue()
        off = self.blob.size
        self.blob.add(np.frombuffer(b, np.uint8), np.uint8)
        self.views.append({'buffer': 0, 'byteOffset': off, 'byteLength': len(b)})
        self.images.append({'name': img.name, 'bufferView': len(self.views) - 1, 'mimeType': 'image/png'})
        self.img_index[img.name] = len(self.images) - 1
        return self.img_index[img.name]

    def material(self, name):
        if name not in self.mat_index:
            self.mat_index[name] = len(self.materials)
            self.materials.append({'name': name})
        return self.mat_index[name]

    def accessor(self, arr, comp, typ, normalized=False, target=None, minmax=False):
        dt = {5126: np.float32, 5123: np.uint16, 5125: np.uint32, 5120: np.int8, 5122: np.int16, 5121: np.uint8}[comp]
        a = np.ascontiguousarray(np.asarray(arr, dtype=dt))
        ncomp = {'SCALAR': 1, 'VEC2': 2, 'VEC3': 3, 'VEC4': 4}[typ]
        count = a.shape[0] if a.ndim > 1 else a.size // ncomp
        stride = None
        data = a
        if comp == 5120 and typ == 'VEC3':          # int8 normals: pad to 4 bytes per element (glTF alignment)
            data = np.zeros((count, 4), np.int8)
            data[:, :3] = a.reshape(count, 3)
            stride = 4
        # byte-identical data with the same stride and target (UVs, normals, indices repeated across meshes and shots)
        # is stored once; the accessors share its bufferView (valid glTF; the player never writes into GLB arrays)
        import hashlib
        vkey = (hashlib.sha1(np.ascontiguousarray(data).tobytes()).hexdigest(), stride, target)
        vi = self.view_keys.get(vkey)
        if vi is None:
            off = self.blob.size
            self.blob.add(data, dt)
            view = {'buffer': 0, 'byteOffset': off, 'byteLength': int(data.nbytes)}
            if stride:
                view['byteStride'] = stride
            if target:
                view['target'] = target
            self.views.append(view)
            vi = self.view_keys[vkey] = len(self.views) - 1
        acc = {'bufferView': vi, 'componentType': comp, 'count': int(count), 'type': typ}
        if normalized:
            acc['normalized'] = True
        if minmax:
            r = a.reshape(count, ncomp).astype(np.float64)
            acc['min'] = [float(x) for x in r.min(axis=0)]
            acc['max'] = [float(x) for x in r.max(axis=0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1

    def _u16_parts(self, geo):
        """config 'prim_u16' (a mesh of >= 65536 vertices, which needs 32-bit indices): [(material, triangles)] parts of
        < 65536 distinct vertices each, one primitive per part: each material group on its own; with 'split' a group
        still too big is cut into runs of consecutive triangles (several primitives with the same material: scene.js
        code that takes only an object's meshes[0] must loop over its meshes). None = nothing to gain."""
        parts = []
        for mat, idx in geo['groups']:
            idx = np.asarray(idx).reshape(-1, 3)
            if len(np.unique(idx)) < 65536:
                parts.append((mat, idx))
                continue
            if self.prim_u16 != 'split':
                return None
            # triangles in Morton order of their centres first: compact runs share few vertices with each other
            cen = np.asarray(geo['pos'], np.float64)[idx].mean(axis=1)
            lo3, hi3 = cen.min(axis=0), cen.max(axis=0)
            cq = np.clip((cen - lo3) / np.maximum(hi3 - lo3, 1e-12) * 1023.0, 0, 1023).astype(np.uint64)
            code = np.zeros(len(idx), np.uint64)
            for ax in range(3):
                x = cq[:, ax]
                x = (x | (x << np.uint64(16))) & np.uint64(0x30000ff)
                x = (x | (x << np.uint64(8))) & np.uint64(0x300f00f)
                x = (x | (x << np.uint64(4))) & np.uint64(0x30c30c3)
                x = (x | (x << np.uint64(2))) & np.uint64(0x9249249)
                code |= x << np.uint64(ax)
            idx = idx[np.argsort(code, kind='stable')]
            k0 = 0
            while k0 < len(idx):
                lo, hi = k0 + 1, len(idx)              # longest run from k0 that fits (binary search)
                while lo < hi:
                    mid = (lo + hi + 1) // 2
                    if len(np.unique(idx[k0:mid])) < 65536:
                        lo = mid
                    else:
                        hi = mid - 1
                parts.append((mat, idx[k0:lo]))
                k0 = lo
        return parts if len(parts) > 1 else None

    def _mesh_parts(self, name, geo, extras, quant, parts):
        """One glTF mesh whose primitives each hold only their own vertices (16-bit indices), quantized in the whole
        mesh's box (one 'dq' for all); GLTFLoader builds the same Group of primitive meshes as for any multi-material
        mesh. Returns the mesh index."""
        P = geo['pos'].astype(np.float64)
        box = (P.min(axis=0), P.max(axis=0))
        share, self.share = self.share, False
        first = len(self.meshes)
        for mat, idx in parts:
            u, inv = np.unique(idx, return_inverse=True)
            sub = {'pos': geo['pos'][u], 'nrm': geo['nrm'][u], 'uvs': {k: np.asarray(v)[u] for k, v in geo['uvs'].items()},
                   'gen': None if geo.get('gen') is None else geo['gen'][u], 'groups': [(mat, inv.reshape(-1, 3))],
                   '_box': box}
            if geo.get('attrs'):
                sub['attrs'] = {k: np.asarray(v)[u] for k, v in geo['attrs'].items()}
            self.mesh(name, sub, extras, quant)
        self.share = share
        m = self.meshes[first]
        for mm in self.meshes[first + 1:]:
            m['primitives'] += mm['primitives']
        del self.meshes[first + 1:]
        return first

    def mesh(self, name, geo, extras=None, quant=True):
        """geo: dict pos (n,3) f32, nrm (n,3) f32, uvs {name: (n,2)}, gen (n,3) or None, groups [(mat, idx (m,3))].
        quant: positions as normalized int16 in the mesh's box (KHR_mesh_quantization); the de-quantisation
        (offset, scale) goes to the mesh extras 'dq' and the player puts it on the primitive's object transform."""
        mkey = self._mesh_key(name, geo, extras, quant) if self.share else None
        if mkey is not None and mkey in self.mesh_keys:
            return self.mesh_keys[mkey]
        parts = self._u16_parts(geo) if (self.prim_u16 and geo['pos'].shape[0] >= 65536 and
                                         not {'dyn', 'proto'} & set(extras or {})) else None
        if parts:
            mi = self._mesh_parts(name, geo, extras, quant, parts)
            if mkey is not None:
                self.mesh_keys[mkey] = mi
            return mi
        n = geo['pos'].shape[0]
        ex = {}
        if quant:
            P = geo['pos'].astype(np.float64)
            # '_box' (_mesh_parts): the whole mesh's box, so every primitive shares the mesh's 'dq'
            lo, hi = geo['_box'] if geo.get('_box') is not None else (P.min(axis=0), P.max(axis=0))
            c = (lo + hi) / 2
            h = np.maximum((hi - lo) / 2, 1e-9)
            q = np.clip(np.round((P - c) / h * 32767.0), -32767, 32767).astype(np.int16)
            q4 = np.zeros((n, 4), np.int16)
            q4[:, :3] = q
            # config 'dedupe_pos': byte-identical quantized positions (the same model in several shots, linked
            # duplicates with the same lightmap seams) share one bufferView, as accessor() does for the rest
            vkey = None
            if self.dedupe_pos:
                import hashlib
                vkey = (hashlib.sha1(q4.tobytes()).hexdigest(), 8, 34962)
            vi = self.view_keys.get(vkey) if vkey else None
            if vi is None:
                off = self.blob.size
                self.blob.add(q4, np.int16)
                self.views.append({'buffer': 0, 'byteOffset': off, 'byteLength': int(q4.nbytes), 'byteStride': 8, 'target': 34962})
                vi = len(self.views) - 1
                if vkey:
                    self.view_keys[vkey] = vi
            self.accessors.append({'bufferView': vi, 'componentType': 5122, 'count': int(n), 'type': 'VEC3',
                                   'normalized': True, 'min': [int(x) for x in q.min(axis=0)],
                                   'max': [int(x) for x in q.max(axis=0)]})     # raw integers (glTF: bounds of a
            # normalized accessor are in the stored component type; three de-normalises them itself)
            attrs = {'POSITION': len(self.accessors) - 1}
            ex['dq'] = [float(x) for x in c] + [float(x) for x in h]
        else:
            attrs = {'POSITION': self.accessor(geo['pos'], 5126, 'VEC3', target=34962, minmax=True)}
        nq = np.clip(np.round(geo['nrm'] * 127.0), -127, 127)
        attrs['NORMAL'] = self.accessor(nq, 5120, 'VEC3', normalized=True, target=34962)
        self.quant = True
        for i, (uvn, uv) in enumerate(geo['uvs'].items()):
            if uvn == 'rtLM' and float(np.min(uv)) >= 0.0 and float(np.max(uv)) <= 1.0:
                # baked lightmap UVs (0..1): normalized unsigned short (KHR_mesh_quantization), half the bytes; the
                # shadow-catcher floors' UVs reach outside 0..1 (their texture covers only the casters' footprint): float
                attrs['TEXCOORD_%d' % i] = self.accessor(np.clip(np.round(np.asarray(uv) * 65535.0), 0, 65535), 5123,
                                                         'VEC2', normalized=True, target=34962)
            else:
                attrs['TEXCOORD_%d' % i] = self.accessor(uv, 5126, 'VEC2', target=34962)
        if geo.get('gen') is not None:
            attrs['_GENERATED'] = self.accessor(geo['gen'], 5126, 'VEC3', target=34962)
        for an, arr in (geo.get('attrs') or {}).items():      # material-read attributes: (x, y, z, alpha) float
            a = np.asarray(arr)
            if self.attr_u8 and a.size and a.min() >= 0.0 and a.max() <= 1.0:
                # config 'attr_u8' (membrane): 0..1 values (AO, wall coordinate, coag) as normalized u8, 1/4 the size;
                # GLTFLoader keeps accessor.normalized, so the shader reads the same vec4 in 0..1
                attrs['_attr_' + an] = self.accessor(np.round(a * 255.0), 5121, 'VEC4', normalized=True, target=34962)
            else:
                attrs['_attr_' + an] = self.accessor(arr, 5126, 'VEC4', target=34962)
        prims = []
        for mat, idx in geo['groups']:
            comp = 5123 if n < 65536 else 5125
            prim = {'attributes': attrs, 'indices': self.accessor(idx.reshape(-1), comp, 'SCALAR', target=34963),
                    'material': self.material(mat)}
            prims.append(prim)
        m = {'name': name, 'primitives': prims}
        ex['uvNames'] = list(geo['uvs'].keys())
        if extras:
            ex.update(extras)
        m['extras'] = ex
        self.meshes.append(m)
        if mkey is not None:
            self.mesh_keys[mkey] = len(self.meshes) - 1
        return len(self.meshes) - 1

    def node(self, name, loc, quat, scl, mesh=None, extras=None):
        nd = {'name': name}
        if any(abs(x) > 0 for x in loc):
            nd['translation'] = [float(x) for x in loc]
        if abs(quat[0] - 1.0) > 1e-9 or any(abs(x) > 0 for x in quat[1:]):
            nd['rotation'] = [float(quat[1]), float(quat[2]), float(quat[3]), float(quat[0])]   # glTF xyzw
        if any(abs(x - 1.0) > 0 for x in scl):
            nd['scale'] = [float(x) for x in scl]
        if mesh is not None:
            nd['mesh'] = mesh
        if extras:
            nd['extras'] = extras
        self.nodes.append(nd)
        return len(self.nodes) - 1

    def write(self, path):
        gl = {'asset': {'version': '2.0', 'generator': 'rt_export.py'},
              'buffers': [{'byteLength': self.blob.size}], 'bufferViews': self.views, 'accessors': self.accessors,
              'meshes': self.meshes, 'nodes': self.nodes, 'scenes': self.scenes, 'scene': 0,
              'materials': self.materials}
        if self.quant:
            gl['extensionsUsed'] = ['KHR_mesh_quantization']
            gl['extensionsRequired'] = ['KHR_mesh_quantization']
        if self.images:
            gl['images'] = self.images
            gl['samplers'] = [{}]
            gl['textures'] = [{'source': i, 'sampler': 0} for i in range(len(self.images))]
        if self.json_f32:
            # node transforms, 'dq', accessor bounds are float32 on the GPU anyway: 0.04999999701976776 -> 0.05
            # (the same float32; ~8 % of the JSON chunk)
            def f32(o):
                if isinstance(o, float):
                    return float(str(np.float32(o)))
                if isinstance(o, dict):
                    return {k: f32(v) for k, v in o.items()}
                if isinstance(o, list):
                    return [f32(v) for v in o]
                return o
            gl = f32(gl)
        js = json.dumps(gl, separators=(',', ':')).encode('utf8')
        js += b' ' * ((-len(js)) % 4)
        bn = self.blob.bytes()
        bn += b'\0' * ((-len(bn)) % 4)
        total = 12 + 8 + len(js) + 8 + len(bn)
        with open(path, 'wb') as fh:
            fh.write(struct.pack('<III', 0x46546C67, 2, total))
            fh.write(struct.pack('<II', len(js), 0x4E4F534A))
            fh.write(js)
            fh.write(struct.pack('<II', len(bn), 0x004E4942))
            fh.write(bn)
        return total


# =============================================================================================== mesh extraction
def attr_safe(name):
    """GLSL-safe attribute identifier (the player's compiler uses the same rule)."""
    import re
    return re.sub(r'[^a-z0-9_]', '_', str(name).lower())


def corner_attr(me, name, corners, lv, tpoly):
    """Per-corner (x, y, z, alpha) of a mesh attribute (Cycles' Attribute node: a float f reads as (f, f, f, 1))."""
    at = me.attributes.get(name) if hasattr(me.attributes, 'get') else (me.attributes[name] if name in me.attributes else None)
    if at is None:
        return None
    n = len(at.data)
    dt = at.data_type
    if dt in ('FLOAT', 'INT', 'BOOLEAN', 'INT8', 'INT32_2D'):
        v = np.empty(n, np.float32) if dt != 'BOOLEAN' else np.empty(n, bool)
        if dt == 'INT32_2D':
            return None
        at.data.foreach_get('value', v)
        v = v.astype(np.float32)
        a = np.stack([v, v, v, np.ones(n, np.float32)], 1)
    elif dt in ('FLOAT_VECTOR', 'FLOAT2'):
        k = 3 if dt == 'FLOAT_VECTOR' else 2
        v = np.empty(n * k, np.float32)
        at.data.foreach_get('vector', v)
        v = v.reshape(n, k)
        a = np.ones((n, 4), np.float32)
        a[:, :k] = v
        if k == 2:
            a[:, 2] = 0.0
    elif dt in ('FLOAT_COLOR', 'BYTE_COLOR'):
        v = np.empty(n * 4, np.float32)
        at.data.foreach_get('color', v)
        a = v.reshape(n, 4)
    else:
        return None
    dom = at.domain
    if dom == 'POINT':
        return a[lv[corners]]
    if dom == 'CORNER':
        return a[corners]
    if dom == 'FACE':
        return a[np.repeat(tpoly, 3)]
    return None


def mesh_arrays(me, need_gen=False, tex_space=None, stable=False, attrs=(), extra_uvs=None, lm_canon=False):
    """Triangulated, vertex-split arrays of a Mesh (evaluated): per corner position / normal / UVs.
    extra_uvs: {name: (n_loops, 2)} UV maps that are not on the mesh (the baked lightmap UVs 'rtLM').
    lm_canon (config 'lm_canon'): the vertex order does not depend on the 'rtLM' values (see below).
    stable=True (dynamic meshes): vertices are split by (vertex, flat face, UV) instead of by rounded values, so
    the vertex count and the index buffer stay the same while the mesh deforms (positions can be interpolated)."""
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    nv = len(me.vertices)
    if nt == 0 or nv == 0:
        return None
    co = np.empty(nv * 3, np.float32)
    me.vertices.foreach_get('co', co)
    co = co.reshape(nv, 3)
    tl = np.empty(nt * 3, np.int64)
    me.loop_triangles.foreach_get('loops', tl)
    tmat = np.empty(nt, np.int64)
    me.loop_triangles.foreach_get('material_index', tmat)
    nl = len(me.loops)
    lv = np.empty(nl, np.int64)
    me.loops.foreach_get('vertex_index', lv)
    cn = np.empty(nl * 3, np.float32)
    me.corner_normals.foreach_get('vector', cn)
    cn = cn.reshape(nl, 3)
    uvs = {}
    for layer in me.uv_layers:
        a = np.empty(nl * 2, np.float32)
        layer.uv.foreach_get('vector', a)
        uvs[layer.name] = a.reshape(nl, 2)
    for k, a in (extra_uvs or {}).items():
        if a is not None and len(a) == nl:
            uvs[k] = np.asarray(a, np.float32)
    corners = tl                                   # corner (loop) indices of every triangle corner
    P = co[lv[corners]]
    N = cn[corners]
    U = {}
    for k, a in uvs.items():
        U[k] = a[corners]
    if stable:
        tpoly = np.empty(nt, np.int64)
        me.loop_triangles.foreach_get('polygon_index', tpoly)
        npoly = len(me.polygons)
        smooth = np.ones(npoly, bool)
        if npoly:
            sm = np.empty(npoly, bool)
            me.polygons.foreach_get('use_smooth', sm)
            smooth = sm
        fid = np.repeat(tpoly, 3)
        flat_key = np.where(smooth[fid], -1, fid)
        keycols = [lv[corners][:, None].astype(np.float64), flat_key[:, None].astype(np.float64)]
    else:
        keycols = [np.round(P * 1e5), np.round(N * 1e3)]
    for k in U:
        if lm_canon and k == 'rtLM':
            continue
        keycols.append(np.round(U[k] * 1e5))
    A = {}
    if attrs:
        tpo = np.empty(nt, np.int64)
        me.loop_triangles.foreach_get('polygon_index', tpo)
        for an in attrs:
            v = corner_attr(me, an, corners, lv, tpo)
            if v is not None:
                A[attr_safe(an)] = v
                if not stable:
                    keycols.append(np.round(v * 1e5))
    key = np.concatenate(keycols, axis=1)
    if lm_canon and 'rtLM' in U:
        # the lightmap seams still split vertices, but a vertex's key holds the first corner of its rtLM class instead
        # of the rtLM values: linked duplicates (and one model in several shots) unwrapped with the same seams get
        # byte-identical positions, normals and indices (shared views, with 'dedupe_pos'); only their rtLM UVs differ
        _, f0, i0 = np.unique(np.concatenate([key, np.round(U['rtLM'] * 1e5)], 1), axis=0, return_index=True,
                              return_inverse=True)
        key = np.concatenate([key, f0[i0.reshape(-1)][:, None].astype(np.float64)], 1)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    inv = inv.reshape(-1)
    pos = P[first]
    if stable:
        nrm = np.zeros((len(first), 3))
        np.add.at(nrm, inv.reshape(-1), N)          # smooth groups: average the corner normals
    else:
        nrm = N[first]
    ln = np.linalg.norm(nrm, axis=1, keepdims=True)
    nrm = nrm / np.maximum(ln, 1e-12)
    uvo = {k: v[first] for k, v in U.items()}
    idx = inv.reshape(nt, 3)
    groups = []
    for mi in sorted(set(tmat.tolist())):
        groups.append((mi, idx[tmat == mi]))
    gen = None
    if need_gen and tex_space is not None:
        loc, size = tex_space
        gen = (pos - (np.asarray(loc) - np.asarray(size))) / np.maximum(2.0 * np.asarray(size), 1e-12)
    out = {'pos': pos.astype(np.float32), 'nrm': nrm.astype(np.float32), 'uvs': uvo, 'groups': groups,
           'gen': None if gen is None else gen.astype(np.float32)}
    if A:
        out['attrs'] = {k: v[first].astype(np.float32) for k, v in A.items()}
    return out


def geo_signature(g):
    if g is None:
        return None
    return (g['pos'].shape[0], tuple((m, i.shape[0], hash(i.tobytes())) for m, i in g['groups']))


# =============================================================================================== node graphs
SKIP_PROPS = {'rna_type', 'name', 'label', 'location', 'width', 'height', 'dimensions', 'inputs', 'outputs',
              'internal_links', 'parent', 'select', 'show_options', 'show_preview', 'hide', 'mute',
              'show_texture', 'bl_idname', 'bl_label', 'bl_description', 'bl_icon', 'bl_static_type',
              'bl_width_default', 'bl_width_min', 'bl_width_max', 'bl_height_default', 'bl_height_min',
              'bl_height_max', 'type', 'use_custom_color', 'color', 'node_tree', 'texture_mapping',
              'color_mapping', 'image_user', 'location_absolute', 'warning_propagation', 'color_tag',
              'is_active_output', 'target', 'object', 'color_ramp', 'image', 'script', 'uv_map', 'layer_name',
              'attribute_name', 'attribute_type', 'from_instancer'}


def sock_value(s):
    if not hasattr(s, 'default_value'):
        return None
    v = s.default_value
    if isinstance(v, (bool, int, float)):
        return float(v)
    if isinstance(v, str) or isinstance(v, bpy.types.ID) or v is None:
        return None
    try:
        return [float(x) for x in v]
    except TypeError:
        return None


def export_tree(nt, ctx):
    """JSON description of a shader node tree: nodes with props, inputs (default or link), outputs."""
    nodes = []
    ids = {n.name: i for i, n in enumerate(nt.nodes)}
    for n in nt.nodes:
        d = {'n': n.name, 't': n.bl_idname}
        props = {}
        for p in n.bl_rna.properties:
            k = p.identifier
            if k in SKIP_PROPS or p.type in ('POINTER', 'COLLECTION'):
                continue
            try:
                v = getattr(n, k)
            except AttributeError:
                continue
            if isinstance(v, (bool, int, float, str)):
                props[k] = v
            else:
                try:
                    props[k] = [float(x) for x in v]
                except TypeError:
                    pass
        if n.bl_idname == 'ShaderNodeValToRGB':
            cr = n.color_ramp
            props['ramp'] = {'interp': cr.interpolation, 'mode': cr.color_mode,
                             'el': [[e.position, list(e.color)] for e in cr.elements]}
        if n.bl_idname == 'ShaderNodeTexCoord' and n.object is not None:
            props['object'] = ctx['obj_id'](n.object)
        if n.bl_idname in ('ShaderNodeUVMap', 'ShaderNodeNormalMap', 'ShaderNodeTangent'):
            props['uv_map'] = getattr(n, 'uv_map', '')
        if n.bl_idname == 'ShaderNodeAttribute':
            props['attribute_name'] = n.attribute_name
            props['attribute_type'] = n.attribute_type
        if n.bl_idname == 'ShaderNodeTexImage':
            img = n.image
            props['tex'] = ctx['image'](img) if (img is not None and 'image' in ctx and img.size[0] > 0) else -1
            props['colorspace'] = 'sRGB' if (img is not None and img.colorspace_settings.name == 'sRGB') else 'Linear'
        if n.bl_idname == 'ShaderNodeGroup' and n.node_tree is not None:
            props['group'] = n.node_tree.name
            ctx['groups'].add(n.node_tree.name)
        if n.bl_idname == 'ShaderNodeOutputMaterial':
            props['is_active_output'] = n.is_active_output
            props['target'] = n.target
        if n.bl_idname == 'ShaderNodeVectorCurve' or n.bl_idname == 'ShaderNodeRGBCurve' or n.bl_idname == 'ShaderNodeFloatCurve':
            curves = []
            n.mapping.update()
            for c in n.mapping.curves:
                curves.append([[p.location[0], p.location[1]] for p in c.points])
            props['curves'] = curves
        d['p'] = props
        ins = []
        for s in n.inputs:
            if not s.enabled and not s.is_linked:
                ins.append([s.name, s.identifier, s.type, None, None, 0])
                continue
            link = None
            if s.is_linked:
                lk = s.links[0]
                if lk.is_valid and not lk.is_muted:
                    fn = lk.from_node
                    # follow reroutes
                    fs = lk.from_socket
                    while fn.bl_idname == 'NodeReroute':
                        if not fn.inputs[0].is_linked:
                            fn = None
                            break
                        l2 = fn.inputs[0].links[0]
                        fn, fs = l2.from_node, l2.from_socket
                    if fn is not None:
                        oi = [k for k, o in enumerate(fn.outputs) if o == fs][0]
                        link = [ids[fn.name], oi]
            ins.append([s.name, s.identifier, s.type, sock_value(s), link, 1 if s.enabled else 0])
        d['i'] = ins
        d['o'] = [[s.name, s.identifier, s.type, 1 if s.enabled else 0] for s in n.outputs]
        if n.bl_idname == 'ShaderNodeValue':
            d['v'] = float(n.outputs[0].default_value)
        if n.bl_idname == 'ShaderNodeRGB':
            d['v'] = [float(x) for x in n.outputs[0].default_value]
        nodes.append(d)
    return nodes


def export_group(ng, ctx):
    d = {'nodes': export_tree(ng, ctx)}
    d['in'] = [[s.name, s.identifier, s.socket_type, sock_value(s) if hasattr(s, 'default_value') else None]
               for s in ng.interface.items_tree if getattr(s, 'item_type', 'SOCKET') == 'SOCKET' and s.in_out == 'INPUT']
    d['out'] = [[s.name, s.identifier, s.socket_type] for s in ng.interface.items_tree
                if getattr(s, 'item_type', 'SOCKET') == 'SOCKET' and s.in_out == 'OUTPUT']
    return d


def tree_needs(nt, acc=None, seen=None):
    """What a material's graph reads besides plain geometry: geometry / instancer attribute names, OBJECT attribute
    names (custom properties), ambient occlusion (bake parameters)."""
    acc = acc if acc is not None else {'geom': set(), 'obj': set(), 'ao': None}
    seen = seen if seen is not None else set()
    if nt is None:
        return acc
    for n in nt.nodes:
        if n.bl_idname == 'ShaderNodeAttribute' and n.attribute_name:
            if n.attribute_type in ('GEOMETRY', 'INSTANCER'):
                acc['geom'].add(n.attribute_name)
            elif n.attribute_type == 'OBJECT':
                acc['obj'].add(n.attribute_name)
        elif n.bl_idname == 'ShaderNodeAmbientOcclusion':
            d = float(n.inputs['Distance'].default_value) if not n.inputs['Distance'].is_linked else 1.0
            a = acc['ao'] or {'dist': 0.0, 'inside': False, 'local': False}
            acc['ao'] = {'dist': max(a['dist'], d), 'inside': a['inside'] or bool(n.inside), 'local': a['local'] or bool(n.only_local)}
        elif n.bl_idname == 'ShaderNodeGroup' and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            tree_needs(n.node_tree, acc, seen)
    return acc


def obj_attr_value(ob, name):
    """Cycles' OBJECT attribute lookup: object custom property, then object data, else 0."""
    for src in (ob, ob.data):
        try:
            v = src.get(name) if src is not None else None
        except TypeError:
            v = None
        if v is None:
            continue
        try:
            return float(v)
        except TypeError:
            try:
                vv = [float(x) for x in v]
                return sum(vv[:3]) / max(1, len(vv[:3]))
            except TypeError:
                return 0.0
    return 0.0


# fixed cosine-weighted hemisphere directions (stratified), local frame z = normal
def _ao_dirs(n=24):
    out = []
    g = (1 + 5 ** 0.5) / 2
    for i in range(n):
        u = (i + 0.5) / n
        phi = 2 * math.pi * ((i / g) % 1.0)
        r = math.sqrt(u)
        out.append((r * math.cos(phi), r * math.sin(phi), math.sqrt(max(0.0, 1 - u))))
    return np.array(out)


def bake_ao(pos_w, nrm_w, bvh, dist, inside=False, n=24):
    """Per-vertex ambient occlusion as the AO node computes it (fraction of cosine-weighted rays from the surface that
    hit nothing within `dist`), against a BVH of the shot's visible geometry (world space)."""
    from mathutils import Vector
    D = _ao_dirs(n)
    out = np.ones(len(pos_w), np.float32)
    eps = max(1e-5, dist * 1e-4)
    for i in range(len(pos_w)):
        N = nrm_w[i] * (-1.0 if inside else 1.0)
        t = np.array([1.0, 0.0, 0.0]) if abs(N[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        T = np.cross(N, t); T /= max(np.linalg.norm(T), 1e-12)
        B = np.cross(N, T)
        o = Vector(pos_w[i] + N * eps)
        hit = 0
        for d in D:
            w = T * d[0] + B * d[1] + N * d[2]
            if bvh.ray_cast(o, Vector(w), dist)[0] is not None:
                hit += 1
        out[i] = 1.0 - hit / len(D)
    return out


def shot_bvh(objs, only=None):
    """BVH of the visible evaluated meshes (world space), for the AO bake."""
    from mathutils.bvhtree import BVHTree
    dg = bpy.context.evaluated_depsgraph_get()
    verts, polys = [], []
    for ob in objs:
        if ob.type != 'MESH' or ob.hide_render or (only is not None and ob is not only):
            continue
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ob.matrix_world
        base = len(verts)
        verts.extend([tuple(mw @ v.co) for v in me.vertices])
        polys.extend([tuple(base + i for i in p.vertices) for p in me.polygons])
        ev.to_mesh_clear()
    return BVHTree.FromPolygons(verts, polys) if polys else None


def track_ids(P_list, R_list=None):
    """Point identity across the samples of a point cloud whose count changes (points created and dropped every
    frame): nearest neighbour of each point's predicted position (last motion continued) among the next sample's
    points, unique, within 0.6 x the cloud's typical spacing. Returns per sample nxt[k] = index of point k in the
    next sample, or -1."""
    out = []
    vel = None
    for s in range(len(P_list) - 1):
        A, B = np.asarray(P_list[s], np.float64), np.asarray(P_list[s + 1], np.float64)
        na, nb = len(A), len(B)
        nxt = -np.ones(na, np.int32)
        if na == 0 or nb == 0:
            out.append(nxt)
            vel = None
            continue
        pred = A + (vel if vel is not None and len(vel) == na else 0.0)
        # typical spacing: median nearest-neighbour distance inside the next sample (chunked brute force)
        def nn(X, Y, same=False):
            best = np.full(len(X), np.inf); arg = np.zeros(len(X), np.int64)
            for c in range(0, len(X), 512):
                d = ((X[c:c + 512, None, :] - Y[None, :, :]) ** 2).sum(-1)
                if same:
                    idx = np.arange(c, min(c + 512, len(X)))
                    d[np.arange(len(idx)), idx] = np.inf
                arg[c:c + 512] = d.argmin(1)
                best[c:c + 512] = d.min(1)
            return np.sqrt(best), arg
        sp = np.median(nn(B, B, True)[0]) if nb > 1 else np.inf
        d, j = nn(pred, B)
        thr = 0.6 * sp if np.isfinite(sp) and sp > 0 else np.inf
        order = np.argsort(d)
        used = np.zeros(nb, bool)
        for k in order:
            if d[k] > thr:
                break
            if not used[j[k]]:
                used[j[k]] = True
                nxt[k] = j[k]
        v = np.zeros((nb, 3))
        ok = nxt >= 0
        v[nxt[ok]] = B[nxt[ok]] - A[ok]
        vel = v
        out.append(nxt)
    out.append(-np.ones(len(P_list[-1]), np.int32))
    return out


def tree_uses(nt, what, seen=None):
    seen = seen if seen is not None else set()
    for n in nt.nodes:
        if n.bl_idname == 'ShaderNodeTexCoord' and what == 'Generated' and n.outputs['Generated'].is_linked:
            return True
        if n.bl_idname == 'ShaderNodeTexCoord' and what == 'Object' and n.outputs['Object'].is_linked and n.object is None:
            return True
        if what == 'Object' and n.bl_idname.startswith('ShaderNodeTex') and 'Vector' in n.inputs and not n.inputs['Vector'].is_linked:
            return True
        if n.bl_idname == 'ShaderNodeGroup' and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            if tree_uses(n.node_tree, what, seen):
                return True
    return False


def tree_uses_uv(nt, seen=None):
    """Does a material read UV coordinates (TexCoord UV, UV Map / Normal Map / Tangent nodes, image textures without a
    vector input)? Used by the 'dyn_uvs' option: changing UVs nobody reads are not baked per sample."""
    seen = seen if seen is not None else set()
    for n in nt.nodes:
        if n.bl_idname == 'ShaderNodeTexCoord' and n.outputs['UV'].is_linked:
            return True
        if n.bl_idname in ('ShaderNodeUVMap', 'ShaderNodeNormalMap', 'ShaderNodeTangent'):
            return True
        if n.bl_idname == 'ShaderNodeTexImage' and not n.inputs['Vector'].is_linked:
            return True
        if n.bl_idname == 'ShaderNodeGroup' and n.node_tree and n.node_tree.name not in seen:
            seen.add(n.node_tree.name)
            if tree_uses_uv(n.node_tree, seen):
                return True
    return False


# =============================================================================================== value probes
def value_probes(mats, groups):
    """[(key, getter)] for every animatable scalar / vector of the materials and node groups."""
    out = []
    for m in mats:
        nt = m.node_tree
        if nt is None:
            continue
        for n in nt.nodes:
            if n.bl_idname == 'ShaderNodeValue':
                out.append(('M|%s|%s|out' % (m.name, n.name), n.outputs[0]))
            for s in n.inputs:
                if not s.is_linked and hasattr(s, 'default_value') and sock_value(s) is not None:
                    out.append(('M|%s|%s|%s' % (m.name, n.name, s.identifier), s))
    for gname in groups:
        ng = bpy.data.node_groups[gname]
        for n in ng.nodes:
            if n.bl_idname == 'ShaderNodeValue':
                out.append(('G|%s|%s|out' % (gname, n.name), n.outputs[0]))
            for s in n.inputs:
                if not s.is_linked and hasattr(s, 'default_value') and sock_value(s) is not None:
                    out.append(('G|%s|%s|%s' % (gname, n.name, s.identifier), s))
    return out


def read_probe(s):
    v = s.default_value
    if isinstance(v, (bool, int, float)):
        return (float(v),)
    return tuple(float(x) for x in v)


# =============================================================================================== track reduction
def reduce_keys(times, vals, tol, kind='lin'):
    """Indices of the samples to keep so linear interpolation stays within tol (per component, absolute).
    vals: (n, k). Greedy: extend each segment as long as every skipped sample is reproduced."""
    n = len(times)
    if n <= 2:
        return list(range(n))
    keep = [0]
    i = 0
    while i < n - 1:
        j = i + 2
        best = i + 1
        while j < n:
            t0, t1 = times[i], times[j]
            seg = vals[i + 1:j]
            ts = (times[i + 1:j] - t0) / (t1 - t0)
            pred = vals[i][None, :] + (vals[j] - vals[i])[None, :] * ts[:, None]
            if kind == 'step':
                ok = np.all(seg == vals[i][None, :])
            else:
                ok = np.all(np.abs(pred - seg) <= tol)
            if not ok:
                break
            best = j
            j += 1
        if kind == 'step':
            # keep the sample BEFORE the change too (so step = value of the last sample <= t)
            best = max(best, i + 1)
        keep.append(best)
        i = best
    return keep


def reduce_frames(times, parts):
    """Samples to keep (indices) so that linear interpolation between the kept samples reproduces every sample within
    tolerance; parts = [(array with the samples on axis 0, absolute tolerance), ...] (config option 'dyn_tol')."""
    n = len(times)
    if n <= 2:
        return list(range(n))
    V = np.concatenate([np.asarray(a, np.float64).reshape(n, -1) / max(float(t), 1e-12) for a, t in parts], axis=1)
    return reduce_keys(np.asarray(times, np.float64), V, 1.0)


def make_track(blob, times, vals, tol, kind='lin'):
    """Reduced keyed track -> {'t': ref, 'v': ref, 'k': ncomp, 'i': interp} or None if constant."""
    vals = np.asarray(vals, np.float64)
    if vals.ndim == 1:
        vals = vals[:, None]
    if np.all(np.abs(vals - vals[0][None, :]) <= (0 if kind == 'step' else tol * 0.5)):
        return None
    times = np.asarray(times, np.float64)
    if kind == 'step':
        ch = [0] + [i for i in range(1, len(times)) if np.any(vals[i] != vals[i - 1])]
        keep = sorted(set(ch))
    else:
        keep = reduce_keys(times, vals, tol, kind)
    return {'t': blob.add(times[keep], np.float32), 'v': blob.add(vals[keep].reshape(-1), np.float32),
            'k': int(vals.shape[1]), 'i': kind, 'n': len(keep)}


def quat_fix(qs):
    """Make a quaternion sequence sign-continuous (w, x, y, z)."""
    qs = np.asarray(qs, np.float64).copy()
    for i in range(1, len(qs)):
        if np.dot(qs[i], qs[i - 1]) < 0:
            qs[i] = -qs[i]
    return qs


# =============================================================================================== the exporter
def light_info(ob):
    d = ob.data
    info = {'type': d.type, 'color': list(d.color), 'energy': d.energy, 'shadow': bool(getattr(d, 'use_shadow', True))}
    if d.type == 'AREA':
        info.update(shape=d.shape, size=d.size, size_y=d.size_y if d.shape in ('RECTANGLE', 'ELLIPSE') else d.size,
                    spread=d.spread)
    elif d.type == 'SPOT':
        info.update(spot_size=d.spot_size, spot_blend=d.spot_blend, radius=d.shadow_soft_size)
    elif d.type == 'POINT':
        info.update(radius=d.shadow_soft_size)
    elif d.type == 'SUN':
        info.update(angle=d.angle)
    info['visible_glossy'] = bool(ob.visible_glossy)
    info['visible_diffuse'] = bool(ob.visible_diffuse)
    ll = ob.light_linking
    rc = ll.receiver_collection
    if rc is not None:
        rec = []
        for o2, co in zip(rc.objects, rc.collection_objects):
            rec.append([o2.name, co.light_linking.link_state])
        for c2, cc in zip(rc.children, rc.collection_children):
            rec.append(['COLL:' + c2.name, cc.light_linking.link_state])
        info['receivers'] = rec
    return info


def instancer_info(ob):
    """GN point instancer (lib.common.point_cloud): (proto object, material) or None."""
    for md in ob.modifiers:
        if md.type != 'NODES' or md.node_group is None:
            continue
        ng = md.node_group
        inst = [n for n in ng.nodes if n.bl_idname == 'GeometryNodeInstanceOnPoints']
        if not inst:
            continue
        oi = [n for n in ng.nodes if n.bl_idname == 'GeometryNodeObjectInfo']
        sm = [n for n in ng.nodes if n.bl_idname == 'GeometryNodeSetMaterial']
        proto = oi[0].inputs['Object'].default_value if oi else None
        mat = sm[0].inputs['Material'].default_value if sm else None
        return proto, mat
    return None


def read_points(ob, attrs=()):
    me = ob.data
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get('co', co)
    r = np.ones(n, np.float32)
    if 'r' in me.attributes:
        me.attributes['r'].data.foreach_get('value', r)
    rot = np.zeros(n * 3, np.float32)
    if 'rot' in me.attributes:
        me.attributes['rot'].data.foreach_get('vector', rot)
    scl = np.ones(n * 3, np.float32)
    if 'scl' in me.attributes:
        me.attributes['scl'].data.foreach_get('vector', scl)
    at = {}
    if attrs and n:
        idx = np.arange(n)
        for an in attrs:
            v = corner_attr(me, an, idx, idx, idx) if an in me.attributes and me.attributes[an].domain == 'POINT' else None
            if v is not None:
                at[attr_safe(an)] = v
    return co.reshape(n, 3), r, rot.reshape(n, 3), scl.reshape(n, 3), at


def export_shot(Q, shot, a, b, cfg, glb, blob, log):
    t_start = time.time()
    LB = None
    if cfg.get('light'):
        # bake feature 'baked' (rt_light.py): Cycles bakes the shot's lighting into lightmaps / an irradiance volume /
        # a reflection environment; it builds and poses the shot itself, so the shot is built again below
        import rt_light
        LB = rt_light.bake_shot(Q, shot, a, b, cfg, cfg['_out'], blob, log)
    lm_uvs = LB['uvs'] if LB else {}
    lit_kind = LB['json'].get('objects', {}) if LB else {}
    S = Q.Scene([shot])
    sh = S.shots[shot]
    scn = bpy.context.scene
    vl = bpy.context.view_layer
    coll = bpy.data.collections['SHOT_' + shot]
    objs = list(coll.all_objects)
    names = {o.name for o in objs}
    step = cfg.get('steps', {}).get(shot, cfg.get('step', 0.25))
    n_s = int(round((b - a) / step)) + 1
    times = np.array([a + step * i for i in range(n_s)], np.float64)
    skip_dyn = set(cfg.get('procedural', {}).get(shot, []))
    xfns = cfg.get('extras', {}).get(shot, {})

    # ---------------- materials / groups in use
    mats = []
    for ob in objs:
        if ob.type == 'MESH':
            for m in ob.data.materials:
                if m is not None and m not in mats:
                    mats.append(m)
        inf = instancer_info(ob) if ob.type == 'MESH' else None
        if inf and inf[1] is not None and inf[1] not in mats:
            mats.append(inf[1])
        if inf and inf[0] is not None:
            for m in inf[0].data.materials:
                if m is not None and m not in mats:
                    mats.append(m)
    groups = set()

    # object ids: glTF node index assigned later; here a shot-local id table
    order = []

    def add_tree(ob):
        if ob in order:
            return
        if ob.parent is not None and ob.parent.name in names:
            add_tree(ob.parent)
        order.append(ob)
    for ob in objs:
        add_tree(ob)
    oid = {ob.name: i for i, ob in enumerate(order)}

    def obj_id(o):
        if o.name not in oid:
            log('  WARN texcoord ref outside the shot: %s' % o.name)
            return -1
        return oid[o.name]
    ctx = {'obj_id': obj_id, 'groups': groups, 'image': glb.image}
    mat_json = {}
    for m in mats:
        if m.node_tree is None:
            mat_json[m.name] = {'nodes': [], 'blend': m.blend_method}
            continue
        mat_json[m.name] = {'nodes': export_tree(m.node_tree, ctx)}
    grp_json = {}
    pending = list(groups)
    while pending:
        g = pending.pop()
        if g in grp_json:
            continue
        before = set(groups)
        grp_json[g] = export_group(bpy.data.node_groups[g], ctx)
        pending.extend(groups - before)
    probes = value_probes(mats, sorted(groups))
    needs = {m.name: tree_needs(m.node_tree) for m in mats}

    def obj_needs(ob, mlist=None):
        acc = {'geom': set(), 'obj': set(), 'ao': None}
        for m in (mlist if mlist is not None else ([m for m in ob.data.materials if m] if ob.type == 'MESH' else [])):
            nd = needs.get(m.name)
            if nd:
                acc['geom'] |= nd['geom']; acc['obj'] |= nd['obj']
                if nd['ao']:
                    acc['ao'] = nd['ao'] if acc['ao'] is None else {'dist': max(acc['ao']['dist'], nd['ao']['dist']),
                                                                    'inside': acc['ao']['inside'] or nd['ao']['inside'],
                                                                    'local': acc['ao']['local'] or nd['ao']['local']}
        if ob.type == 'MESH':
            acc['geom'] -= {u.name for u in ob.data.uv_layers}
        return acc
    # build-time values = what the graph JSON above carries; a value the shot sets once (activate / apply) and then
    # keeps must still reach the player, so constant probes are compared against these, not dropped
    probe_defaults = [read_probe(s) for _, s in probes]

    # ---------------- sampling
    inst = {}
    for ob in objs:
        if ob.type == 'MESH':
            inf = instancer_info(ob)
            if inf:
                inst[ob.name] = inf
    inst_attrs = {}
    for nm, (proto, pmat) in inst.items():
        ml = [pmat] if pmat is not None else ([m for m in proto.data.materials if m] if proto is not None else [])
        inst_attrs[nm] = sorted(obj_needs(bpy.data.objects[nm], ml)['geom'])
    oattr_objs = [(i, ob, sorted(obj_needs(ob)['obj'])) for i, ob in enumerate(order) if ob.type == 'MESH']
    oattr_objs = [x for x in oattr_objs if x[2]]
    mod_objs = [ob for ob in objs if ob.type == 'MESH' and ob.modifiers and ob.name not in inst]
    if cfg.get('detect_rebuild'):
        # config option (amc): meshes the scene rebuilds IN PLACE every frame (bmesh.to_mesh into the same datablock,
        # so the data name never changes) are found by their evaluated geometry, like modifier meshes
        mod_objs = [ob for ob in objs if ob.type == 'MESH' and ob.name not in inst]
    rec = {'mat': [], 'vis': [], 'light': [], 'lens': [], 'exp': [], 'probe': [], 'data': [], 'pts': [],
           'ev': []}
    dyn_geo = {}            # name -> list of per-sample geometry (only for dynamic objects, filled in pass 2)
    t0 = time.time()
    S.activate(shot, int(a))
    for k, t in enumerate(times):
        scn.frame_current = int(math.floor(t))
        sh.apply(float(t) if abs(t - round(t)) > 1e-9 else int(round(t)))
        vl.update()
        dg = bpy.context.evaluated_depsgraph_get()
        M = []
        for ob in order:
            if ob.parent is not None and ob.parent.name in names:
                ml = ob.parent.matrix_world.inverted_safe() @ ob.matrix_world
            else:
                ml = ob.matrix_world.copy()
            loc, rot, scl = ml.decompose()
            M.append((tuple(loc), tuple(rot), tuple(scl)))
        rec['mat'].append(M)
        rec['vis'].append([0.0 if ob.hide_render else 1.0 for ob in order])
        rec['light'].append([(ob.data.energy, *ob.data.color, getattr(ob.data, 'spot_size', 0.0),
                              getattr(ob.data, 'size', 0.0), getattr(ob.data, 'size_y', 0.0))
                             if ob.type == 'LIGHT' else None for ob in order])
        rec['lens'].append(sh.cam.data.lens)
        rec['exp'].append(float(getattr(sh, 'exposure', 0.0)))
        rec['probe'].append([read_probe(s) for _, s in probes])
        rec['data'].append([ob.data.name if ob.type == 'MESH' else '' for ob in order])
        rec['pts'].append({nm: read_points(bpy.data.objects[nm], inst_attrs[nm]) for nm in inst})
        rec.setdefault('oattr', []).append([[obj_attr_value(ob, an) for an in ans] for _, ob, ans in oattr_objs])
        dof = sh.cam.data.dof
        if dof.focus_object is not None:
            cm = sh.cam.matrix_world
            fd = abs((cm.inverted_safe() @ dof.focus_object.matrix_world.translation).z)
        else:
            fd = dof.focus_distance
        rec.setdefault('dof', []).append((float(fd), float(dof.aperture_fstop), 1.0 if dof.use_dof else 0.0))
        sig = {}
        for ob in mod_objs:
            me = ob.evaluated_get(dg).data
            nvv = len(me.vertices)
            co = np.empty(nvv * 3, np.float32)
            me.vertices.foreach_get('co', co)
            sig[ob.name] = (nvv, float(co[:600].sum()) if nvv else 0.0, float(co.sum()) if nvv else 0.0)
        rec['ev'].append(sig)
        rec.setdefault('extra', []).append({k: float(fn(sh, float(t))) for k, fn in xfns.items()})
    log('  %s: %d samples (step %.3g) in %.1fs' % (shot, n_s, step, time.time() - t0))

    # dynamic meshes: data name changes (set_mesh) or evaluated geometry changes (modifiers)
    dyn = set()
    for i, ob in enumerate(order):
        if ob.type != 'MESH' or ob.name in inst:
            continue
        names_seq = [r[i] for r in rec['data']]
        if any(x != names_seq[0] for x in names_seq):
            dyn.add(ob.name)
    for ob in mod_objs:
        s = [r[ob.name] for r in rec['ev']]
        if any(x != s[0] for x in s):
            dyn.add(ob.name)
    dyn_baked = sorted(d for d in dyn if d not in skip_dyn)
    log('  dynamic meshes: %s; procedural (JS): %s' % (sorted(dyn), sorted(dyn & skip_dyn)))

    # ---------------- visibility + reference sample per object (geometry is taken where it is visible)
    vis = np.array(rec['vis'])                    # (n_s, n_obj)
    ref_k = {}
    for i, ob in enumerate(order):
        ks = np.nonzero(vis[:, i] > 0.5)[0]
        ref_k[ob.name] = int(ks[0]) if len(ks) else 0

    # ---------------- geometry
    glb_scene_nodes = []
    node_of = {}
    mesh_cache = {}
    need_gen = {m.name: tree_uses(m.node_tree, 'Generated') for m in mats if m.node_tree is not None}
    # object-space shading (TexCoord Object without a reference object) needs real object coordinates: those meshes
    # keep float positions (the de-quantisation lives on the object transform, which the shader cannot see)
    need_obj = {m.name: tree_uses(m.node_tree, 'Object') for m in mats if m.node_tree is not None}
    objects_json = []
    dyn_json = {}

    def geom_of(ob, me, stable=False):
        mlist = [m.name if m else '' for m in ob.data.materials] or ['']
        xu = None
        if not stable and ob.name in lm_uvs:
            xu = {'rtLM': lm_uvs[ob.name]}
            if len(lm_uvs[ob.name]) != len(me.loops):
                log('  WARN %s: lightmap UVs for %d loops, mesh has %d: lit by the volume instead' % (
                    ob.name, len(lm_uvs[ob.name]), len(me.loops)))
                xu = None
                lit_kind[ob.name] = 'vol'
        g = mesh_arrays(me, need_gen=any(need_gen.get(m, False) for m in mlist),
                        tex_space=(tuple(ob.data.texspace_location), tuple(ob.data.texspace_size)), stable=stable,
                        attrs=sorted(obj_needs(ob)['geom']), extra_uvs=xu, lm_canon=bool(cfg.get('lm_canon')))
        if g is None:
            return None
        g['groups'] = [(mlist[min(mi, len(mlist) - 1)], idx) for mi, idx in g['groups']]
        return g

    # pass 2 over the samples for dynamic meshes (only the ones baked)
    if dyn_baked:
        for k, t in enumerate(times):
            scn.frame_current = int(math.floor(t))
            sh.apply(float(t) if abs(t - round(t)) > 1e-9 else int(round(t)))
            vl.update()
            dg = bpy.context.evaluated_depsgraph_get()
            for nm in dyn_baked:
                ob = bpy.data.objects[nm]
                ev = ob.evaluated_get(dg)
                me = ev.to_mesh()
                g = geom_of(ob, me, stable=True)
                ev.to_mesh_clear()
                dyn_geo.setdefault(nm, []).append(g)
        # pose back to the reference state for the static geometry below
    # static geometry at each object's reference sample: group objects by reference sample
    by_k = {}
    for ob in order:
        if ob.type == 'MESH' and ob.name not in dyn and ob.name not in inst:
            by_k.setdefault(ref_k[ob.name], []).append(ob)
    static_geo = {}
    n_ao = 0
    t_ao = time.time()

    def static_key(ob):
        # AO depends on where the object stands: no sharing of mesh data between objects then; nor with own
        # lightmap UVs (each object has its own place in the shot's atlas)
        return None if (ob.modifiers or obj_needs(ob)['ao'] or ob.name in lm_uvs) else ob.data.name
    for k in sorted(by_k):
        t = times[k]
        scn.frame_current = int(math.floor(t))
        sh.apply(float(t) if abs(t - round(t)) > 1e-9 else int(round(t)))
        vl.update()
        dg = bpy.context.evaluated_depsgraph_get()
        bvh_all = None
        for ob in by_k[k]:
            key = static_key(ob)
            if key is not None and key in static_geo:
                continue
            ev = ob.evaluated_get(dg)
            me = ev.to_mesh()
            g = geom_of(ob, me)
            ev.to_mesh_clear()
            ao = obj_needs(ob)['ao']
            if g is not None and ao:
                if ao['local']:
                    bvh = shot_bvh([ob], only=ob)
                else:
                    bvh_all = bvh_all or shot_bvh(objs)
                    bvh = bvh_all
                mw = np.array(ob.matrix_world)
                pw = g['pos'] @ mw[:3, :3].T + mw[:3, 3]
                nw = g['nrm'] @ np.linalg.inv(mw[:3, :3])
                nw /= np.maximum(np.linalg.norm(nw, axis=1, keepdims=True), 1e-12)
                occ = bake_ao(pw, nw, bvh, ao['dist'], ao['inside']) if bvh is not None else np.ones(len(pw), np.float32)
                g.setdefault('attrs', {})['rt_ao'] = np.stack([occ, occ, occ, np.ones_like(occ)], 1).astype(np.float32)
                n_ao += len(pw)
            static_geo[key if key is not None else '#' + ob.name] = g
    if n_ao:
        log('  AO baked on %d vertices in %.1fs' % (n_ao, time.time() - t_ao))

    # ---------------- nodes
    for i, ob in enumerate(order):
        loc, rot, scl = rec['mat'][0][i]           # rest pose = first sample (tracks override it)
        mesh_idx = None
        extras = {'rt': i, 'bt': ob.type}
        if ob.type == 'MESH':
            camvis = bool(ob.visible_camera)
            extras['cam'] = camvis
            if ob.name in inst:
                pass
            elif ob.name in dyn and ob.name in skip_dyn:
                extras['proc'] = True
            elif ob.name in dyn:
                seq = dyn_geo[ob.name]
                first = next((g for g in seq if g is not None), None)
                if first is not None:
                    mesh_idx = glb.mesh(ob.name + '_dyn0', first, {'dyn': True}, quant=False)
                extras['dyn'] = True
            else:
                key = static_key(ob)
                ck = key if key is not None else '#' + ob.name
                g = static_geo.get(ck)
                if g is not None and camvis and vis[:, i].max() > 0.5:
                    if ck not in mesh_cache:
                        objspace = any(need_obj.get(m, False) for m, _ in g['groups'])
                        # config 'quant_objspace' (membrane): objects listed there are quantized even with
                        # object-space materials; the scene's scene.js de-quantises rtOPos from the mesh's 'dq' extras
                        if ob.name in cfg.get('quant_objspace', ()):
                            objspace = False
                        mesh_cache[ck] = glb.mesh(ob.data.name, g, quant=not objspace)
                    mesh_idx = mesh_cache[ck]
            if ob.is_shadow_catcher:
                extras['catcher'] = True
        nd = glb.node(ob.name, loc, rot, scl, mesh_idx, extras)
        node_of[ob.name] = nd
    for ob in order:
        p = ob.parent
        if p is not None and p.name in names:
            pn = glb.nodes[node_of[p.name]]
            pn.setdefault('children', []).append(node_of[ob.name])
    roots = [node_of[ob.name] for ob in order if not (ob.parent is not None and ob.parent.name in names)]
    root = glb.node('SHOT_' + shot, (0, 0, 0), (1, 0, 0, 0), (1, 1, 1), None, {'shot': shot})
    glb.nodes[root]['children'] = roots
    glb.scenes.append({'name': shot, 'nodes': [root]})
    node_base = node_of[order[0].name] if order else 0

    # ---------------- tracks
    tracks = []
    tol_loc = cfg.get('tol_loc', 1e-4)
    for i, ob in enumerate(order):
        L = np.array([rec['mat'][k][i][0] for k in range(n_s)])
        R = quat_fix([rec['mat'][k][i][1] for k in range(n_s)])
        Sc = np.array([rec['mat'][k][i][2] for k in range(n_s)])
        scale_ref = max(1e-6, float(np.abs(L).max()) * 1e-5, tol_loc)
        for kind, arr, tol, interp in (('loc', L, scale_ref, 'lin'), ('rot', R, 2e-5, 'lin'),
                                       ('scl', Sc, 1e-5 + float(np.abs(Sc).max()) * 1e-5, 'lin')):
            tr = make_track(blob, times, arr, tol, interp)
            if tr:
                tr.update(o=i, p=kind)
                tracks.append(tr)
        trv = make_track(blob, times, vis[:, i], 0, 'step')
        if trv:
            trv.update(o=i, p='vis')
            tracks.append(trv)
        if ob.type == 'LIGHT':
            Lt = np.array([rec['light'][k][i] for k in range(n_s)])
            for j, nm in enumerate(('energy', 'r', 'g', 'b', 'spot_size', 'size', 'size_y')):
                tr = make_track(blob, times, Lt[:, j], 1e-5 * max(1.0, float(np.abs(Lt[:, j]).max())), 'lin')
                if tr:
                    tr.update(o=i, p='light_' + nm)
                    tracks.append(tr)
    tr = make_track(blob, times, np.array(rec['lens']), 1e-4, 'lin')
    if tr:
        tr.update(o=-1, p='lens')
        tracks.append(tr)
    tr = make_track(blob, times, np.array(rec['exp']), 1e-5, 'step')
    if tr:
        tr.update(o=-1, p='exposure')
        tracks.append(tr)
    for k in xfns:
        arr = np.array([e[k] for e in rec['extra']])
        tr = make_track(blob, times, arr, 1e-6 * max(1.0, float(np.abs(arr).max())), 'lin')
        if tr is None:
            tr = {'t': blob.add(times[:1], np.float32), 'v': blob.add(arr[:1], np.float32), 'k': 1, 'i': 'lin', 'n': 1}
        tr.update(o=-1, p='extra', key=k)
        tracks.append(tr)
    # OBJECT attributes (custom properties read by Attribute nodes): one track per object and name, even if constant
    for j, (i, ob, ans) in enumerate(oattr_objs):
        for q, an in enumerate(ans):
            arr = np.array([rec['oattr'][k][j][q] for k in range(n_s)])
            tr = make_track(blob, times, arr, 1e-5 * max(1.0, float(np.abs(arr).max())), 'lin')
            if tr is None:
                tr = {'t': blob.add(times[:1], np.float32), 'v': blob.add(arr[:1], np.float32), 'k': 1, 'i': 'lin', 'n': 1}
            tr.update(o=i, p='oattr', key=an)
            tracks.append(tr)
    # camera depth of field: focus distance and f-stop
    dofa = np.array(rec['dof'])
    if dofa[:, 2].max() > 0.5:
        for c, nm in ((0, 'dof_focus'), (1, 'dof_fstop')):
            tr = make_track(blob, times, dofa[:, c], 1e-5 * max(1.0, float(np.abs(dofa[:, c]).max())), 'lin')
            if tr:
                tr.update(o=-1, p=nm)
                tracks.append(tr)
    # material / group values
    nval = 0
    for j, (key, _) in enumerate(probes):
        arr = np.array([rec['probe'][k][j] for k in range(n_s)])
        tol = 1e-5 * max(1.0, float(np.abs(arr).max()))
        if np.all(arr == arr[0][None, :]):
            if np.allclose(arr[0], probe_defaults[j], rtol=0, atol=1e-6):
                continue                       # never changes and equals the graph's value: nothing to bake
            # constant over the shot but set by the scene (activate / apply) to another value than the graph's
            tr = {'t': blob.add(times[:1], np.float32), 'v': blob.add(arr[:1].reshape(-1), np.float32),
                  'k': int(arr.shape[1]), 'i': 'lin', 'n': 1}
        else:
            tr = make_track(blob, times, arr, tol, 'lin')
            if tr is None:                     # within tolerance of constant: one sample at the mean
                if np.allclose(arr.mean(axis=0), probe_defaults[j], rtol=0, atol=max(tol, 1e-6)):
                    continue
                tr = {'t': blob.add(times[:1], np.float32), 'v': blob.add(arr.mean(axis=0), np.float32),
                      'k': int(arr.shape[1]), 'i': 'lin', 'n': 1}
        if tr:
            tr.update(o=-1, p='val', key=key)
            tracks.append(tr)
            nval += 1
    # point instancers
    inst_json = {}
    for nm, (proto, pmat) in inst.items():
        pg = mesh_arrays(proto.data) if proto is not None else None
        if pg is None:
            continue
        pg['groups'] = [((pmat.name if pmat else (proto.data.materials[0].name if proto.data.materials else '')), idx)
                        for _, idx in pg['groups']]
        mi = glb.mesh(proto.name, pg, {'proto': nm}, quant=False)
        counts = [len(r[nm][1]) for r in rec['pts']]
        same = all(c == counts[0] for c in counts)
        smp = []
        anames = sorted(rec['pts'][0][nm][4].keys()) if rec['pts'] else []
        if same:
            P = np.stack([r[nm][0] for r in rec['pts']])
            Rr = np.stack([r[nm][1] for r in rec['pts']])
            Ro = np.stack([r[nm][2] for r in rec['pts']])
            Sx = np.stack([r[nm][3] for r in rec['pts']])
            Av = {an: np.stack([r[nm][4][an] for r in rec['pts']]) for an in anames}
            ikeep = None
            if cfg.get('dyn_tol'):
                # config option 'dyn_tol' (amc): only the samples linear interpolation needs; key 't' = their times
                tol = cfg.get('dyn_tols', {}).get(shot, cfg['dyn_tol'])
                ikeep = reduce_frames(times, [(P, tol), (Rr, tol), (Ro, 1e-3), (Sx, 1e-3)] + [(v, 1e-3) for v in Av.values()])
                P, Rr, Ro, Sx = P[ikeep], Rr[ikeep], Ro[ikeep], Sx[ikeep]
                Av = {an: v[ikeep] for an, v in Av.items()}
                log('  instancer %s: %d of %d samples kept' % (nm, len(ikeep), len(times)))
            inst_json[nm] = {'mesh': mi, 'n': counts[0], 'same': True, 'pos': blob.add(P.reshape(-1), np.float32),
                             'r': blob.add(Rr.reshape(-1), np.float32), 'rot': blob.add(Ro.reshape(-1), np.float32),
                             'scl': blob.add(Sx.reshape(-1), np.float32)}
            if ikeep is not None:
                inst_json[nm]['t'] = [float(times[k]) for k in ikeep]
            if anames:
                inst_json[nm]['attrs'] = {an: blob.add(Av[an].reshape(-1), np.float32) for an in anames}
        else:
            nxts = track_ids([r[nm][0] for r in rec['pts']])
            for r, nx in zip(rec['pts'], nxts):
                p, rr, ro, sx, at = r[nm]
                smp.append([blob.add(p.reshape(-1), np.float32), blob.add(rr, np.float32),
                            blob.add(ro.reshape(-1), np.float32), blob.add(sx.reshape(-1), np.float32),
                            blob.add(nx, np.int32) if len(nx) else None,
                            {an: blob.add(at[an].reshape(-1), np.float32) for an in anames if an in at} or None])
            inst_json[nm] = {'mesh': mi, 'counts': counts, 'same': False, 'samples': smp}
            if anames:
                inst_json[nm]['attrs'] = {an: None for an in anames}
            matched = sum(int((nx >= 0).sum()) for nx in nxts[:-1])
            log('  instancer %s: varying count %d-%d, %.0f %% of points matched to the next sample' % (
                nm, min(counts), max(counts), 100.0 * matched / max(1, sum(counts[:-1]))))
        inst_json[nm]['obj'] = oid[nm]
    # dynamic meshes
    for nm in dyn_baked:
        seq = dyn_geo[nm]
        sigs = [geo_signature(g) for g in seq]
        entry = {'obj': oid[nm], 'samples': []}
        # runs of identical topology share index / uv buffers; positions + normals per sample
        cur_sig = None
        cur_run = None
        prev_key = None
        runs = []
        # config option 'dyn_uvs' (amc): UVs that change within a run of fixed topology (ribbons whose UV.x is the
        # arc length) are written per sample (sample element 5, run key 'suvs'), else the run's first UVs are used
        uvvar = [False] * len(seq)
        reads_uv = any(m is not None and m.node_tree is not None and tree_uses_uv(m.node_tree)
                       for m in bpy.data.objects[nm].data.materials)
        if cfg.get('dyn_uvs') and reads_uv:
            k0 = 0
            while k0 < len(seq):
                if seq[k0] is None:
                    k0 += 1
                    continue
                k1 = k0
                while k1 + 1 < len(seq) and seq[k1 + 1] is not None and sigs[k1 + 1] == sigs[k0]:
                    k1 += 1
                vary = any(u in seq[q]['uvs'] and not np.array_equal(seq[q]['uvs'][u], seq[k0]['uvs'][u])
                           for q in range(k0 + 1, k1 + 1) for u in seq[k0]['uvs'])
                for q in range(k0, k1 + 1):
                    uvvar[q] = vary
                k0 = k1 + 1
        # config option 'dyn_tol' (amc): within each run only the samples linear interpolation needs (positions and
        # attributes / UVs within dyn_tol scene units, normals within 0.03); entry key 't' = the kept samples' times
        keepset = None
        if cfg.get('dyn_tol'):
            tol = cfg.get('dyn_tols', {}).get(shot, cfg['dyn_tol'])
            keepset = set()
            k0 = 0
            while k0 < len(seq):
                if seq[k0] is None:
                    keepset.add(k0)
                    k0 += 1
                    continue
                k1 = k0
                while k1 + 1 < len(seq) and seq[k1 + 1] is not None and sigs[k1 + 1] == sigs[k0]:
                    k1 += 1
                ids = list(range(k0, k1 + 1))
                parts = [(np.stack([seq[q]['pos'] for q in ids]), tol), (np.stack([seq[q]['nrm'] for q in ids]), 0.03)]
                for an in sorted((seq[k0].get('attrs') or {}).keys()):
                    parts.append((np.stack([seq[q]['attrs'][an] for q in ids]), tol))
                if uvvar[k0]:
                    for u in sorted(seq[k0]['uvs'].keys()):
                        parts.append((np.stack([seq[q]['uvs'][u] for q in ids]), tol))
                keepset.update(k0 + x for x in reduce_frames(times[k0:k1 + 1], parts))
                k0 = k1 + 1
            entry['t'] = [float(times[k]) for k in sorted(keepset)]
        for k, g in enumerate(seq):
            if keepset is not None and k not in keepset:
                continue
            if g is None:
                entry['samples'].append(-1)
                cur_sig = None
                continue
            if sigs[k] != cur_sig:
                cur_sig = sigs[k]
                run = {'groups': [[m, blob.add(idx.reshape(-1), np.uint32 if g['pos'].shape[0] >= 65536 else np.uint16)]
                                  for m, idx in g['groups']],
                       'uvs': {u: blob.add(v.reshape(-1), np.float32) for u, v in g['uvs'].items()},
                       'n': int(g['pos'].shape[0])}
                if g.get('gen') is not None:
                    run['gen'] = blob.add(g['gen'].reshape(-1), np.float32)
                runs.append(run)
                cur_run = len(runs) - 1
            hk = hash(g['pos'].tobytes() + b''.join(v.tobytes() for v in (g.get('attrs') or {}).values())
                      + (b''.join(v.tobytes() for v in g['uvs'].values()) if uvvar[k] else b''))
            if prev_key == (cur_run, hk):
                entry['samples'].append(entry['samples'][-1])
                continue
            prev_key = (cur_run, hk)
            pos = blob.add(g['pos'].reshape(-1), np.float32)
            nq = np.clip(np.round(g['nrm'] * 127.0), -127, 127).astype(np.int8)
            nrm = blob.add(nq.reshape(-1), np.int8)
            smp_e = [cur_run, pos, nrm]
            if g.get('attrs'):
                runs[cur_run]['sattrs'] = sorted(g['attrs'].keys())
                smp_e.append({an: blob.add(v.reshape(-1), np.float32) for an, v in g['attrs'].items()})
            if uvvar[k]:
                if len(smp_e) < 4:
                    smp_e.append(None)
                runs[cur_run]['suvs'] = sorted(g['uvs'].keys())
                smp_e.append({u: blob.add(v.reshape(-1), np.float32) for u, v in g['uvs'].items()})
            entry['samples'].append(smp_e)
        entry['runs'] = runs
        dyn_json[nm] = entry
        log('  dynamic %s: %d samples (%d kept), %d topology runs%s' % (nm, len(seq), len(entry['samples']), len(runs),
                                                                       ', per-sample UVs' if any(uvvar) else ''))

    # ---------------- objects / lights / camera
    for i, ob in enumerate(order):
        o = {'name': ob.name, 'type': ob.type, 'node': node_of[ob.name],
             'parent': oid[ob.parent.name] if (ob.parent is not None and ob.parent.name in names) else -1}
        if ob.type == 'MESH':
            o['mats'] = [m.name if m else '' for m in ob.data.materials]
            if not ob.visible_camera:
                o['cam'] = False
            if ob.is_shadow_catcher:
                o['catcher'] = True
            if ob.name in inst:
                o['instancer'] = True
            if ob.name in dyn:
                o['dyn'] = 'proc' if ob.name in skip_dyn else 'bake'
            vs = {}
            for k in ('visible_glossy', 'visible_diffuse', 'visible_shadow', 'visible_transmission'):
                if not getattr(ob, k):
                    vs[k] = False
            if vs:
                o['ray'] = vs
            if vis[:, i].max() < 0.5:
                o['never'] = True
            if lit_kind.get(ob.name):
                o['lit'] = lit_kind[ob.name]            # 'lm' (lightmap UVs 'rtLM') | 'vol' (irradiance volume)
        if ob.type == 'LIGHT':
            o['light'] = light_info(ob)
        objects_json.append(o)
    cam = sh.cam
    cam_json = {'obj': oid[cam.name], 'sensor_fit': cam.data.sensor_fit, 'sensor_width': cam.data.sensor_width,
                'sensor_height': cam.data.sensor_height, 'lens': rec['lens'][0], 'shift': [cam.data.shift_x, cam.data.shift_y],
                'clip': [cam.data.clip_start, cam.data.clip_end], 'type': cam.data.type}
    if any(d[2] > 0.5 for d in rec['dof']):
        cam_json['dof'] = {'use': True, 'focus': rec['dof'][0][0], 'fstop': rec['dof'][0][1],
                           'unit': float(bpy.context.scene.unit_settings.scale_length or 1.0)}
    shot_json = {'range': [a, b], 'step': step, 'samples': n_s, 'scene': len(glb.scenes) - 1,
                 'node_base': node_base, 'objects': objects_json, 'camera': cam_json,
                 'exposure': rec['exp'][0], 'transparent_glass': bool(getattr(sh, 'transparent_glass', True)),
                 'materials': mat_json, 'groups': grp_json, 'tracks': tracks, 'instancers': inst_json,
                 'dynamic': dyn_json, 'procedural': sorted(dyn & skip_dyn)}
    if LB:
        shot_json['light'] = {k: v for k, v in LB['json'].items() if k != 'objects'}
    log('  %s: %d objects, %d materials, %d groups, %d tracks (%d value), %d dynamic, %d instancers, %.1fs' % (
        shot, len(order), len(mats), len(grp_json), len(tracks), nval, len(dyn_json), len(inst_json),
        time.time() - t_start))
    return shot_json


def world_json(Q, cfg):
    """World node tree (evaluated in JS into the reflection environment)."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    Q.build_world()
    w = bpy.context.scene.world
    ctx = {'obj_id': lambda o: -1, 'groups': set()}
    return {'nodes': export_tree(w.node_tree, ctx)}


def run(scene_dir, out_dir, cfg):
    t0 = time.time()
    sys.path.insert(0, scene_dir)
    os.chdir(scene_dir)
    import scene as Q
    os.makedirs(out_dir, exist_ok=True)
    logf = open(os.path.join(scene_dir, 'rt_export.log'), 'w')          # next to the scene code, not on the site

    def log(s):
        print(s, flush=True)
        logf.write(s + '\n')
    cfg = dict(cfg)
    cfg['_out'] = out_dir
    glb = GlbWriter()
    glb.share = bool(cfg.get('share_meshes', False))
    glb.attr_u8 = bool(cfg.get('attr_u8', False))
    glb.dedupe_pos = bool(cfg.get('dedupe_pos', False))
    glb.json_f32 = bool(cfg.get('json_f32', False))
    glb.prim_u16 = cfg.get('prim_u16', False)
    blob = Blob()
    only = cfg.get('only')
    shots = {}
    for shot, a, b in Q.TIMELINE:
        if only and shot not in only:
            continue
        log('[rt_export] shot %s %d-%d' % (shot, a, b))
        shots[shot] = export_shot(Q, shot, a, b, cfg, glb, blob, log)
    view = None
    try:
        bpy.ops.wm.read_factory_settings(use_empty=True)
        Q.setup_render(bpy.context.scene)
        vs = bpy.context.scene.view_settings
        view = {'transform': vs.view_transform, 'look': vs.look, 'exposure': vs.exposure, 'gamma': vs.gamma,
                'display': bpy.context.scene.display_settings.display_device}
    except Exception as e:  # noqa
        log('  view settings: %s' % e)
    index = {'format': FMT, 'scene': cfg.get('name', os.path.basename(os.path.dirname(scene_dir))),
             'frames': [Q.FRAME_START, Q.FRAME_END],
             'timeline': [[s, a, b] for s, a, b in Q.TIMELINE if (not only or s in only)],
             'stages': [list(s) for s in getattr(Q, 'STAGES', [])],
             'keys': list(getattr(Q, 'KEYS', [])), 'view': view,
             'world': world_json(Q, cfg),
             'edge_fade': cfg.get('edge_fade', 0.06),
             'features': list(cfg.get('features', [])) + (['baked'] if cfg.get('light') else []),     # opt-in player behaviour (rt-player.js this.feat)
             'shots': shots, 'glb_nodes': len(glb.nodes)}
    gsize = glb.write(os.path.join(out_dir, 'scene.glb'))
    with open(os.path.join(out_dir, 'bake.bin'), 'wb') as fh:
        fh.write(blob.bytes())
    # the byte sizes of the two files this index belongs to: the player refetches / refuses a mismatched set
    index['glb_bytes'] = gsize
    index['bin_bytes'] = blob.size
    def _plain(o, path='index'):
        # numpy values that slipped into the index -> plain JSON (and say where, so the exporter can be fixed)
        if isinstance(o, dict):
            return {k: _plain(v, path + '.' + str(k)) for k, v in o.items()}
        if isinstance(o, (list, tuple)):
            return [_plain(v, path + '[%d]' % i) for i, v in enumerate(o)]
        if isinstance(o, np.ndarray):
            log('  WARN numpy array in bake.json at %s' % path)
            return o.tolist()
        if isinstance(o, np.generic):
            return o.item()
        return o
    with open(os.path.join(out_dir, 'bake.json'), 'w') as fh:
        json.dump(_plain(index), fh, separators=(',', ':'))
    log('[rt_export] scene.glb %.2f MB, bake.bin %.2f MB, bake.json %.2f MB, %.1fs' % (
        gsize / 1e6, blob.size / 1e6, os.path.getsize(os.path.join(out_dir, 'bake.json')) / 1e6, time.time() - t0))
    log(refresh_file_bundle(out_dir))
    logf.close()


def refresh_file_bundle(out_dir):
    """the page's file:// bundle (rt/file-bundle.js, make_file_bundle.py next to this file) rebuilt from the new files;
    without it a reader who opens the site from disk would get the old scene. Returns one log line."""
    tool = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'make_file_bundle.py')
    if os.path.basename(os.path.normpath(out_dir)) != 'rt' or not os.path.isfile(tool):
        return '[rt_export] REMINDER: run  python3 -I %s <page folder>  (file:// bundle not rebuilt)' % tool
    try:
        import importlib.util
        sys.dont_write_bytecode = True           # no __pycache__ next to the tools
        spec = importlib.util.spec_from_file_location('make_file_bundle', tool)
        mfb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mfb)
        mfb.main([os.path.dirname(os.path.normpath(out_dir))])
        return '[rt_export] file:// bundle rebuilt: %s' % os.path.join(out_dir, 'file-bundle.js')
    except Exception as e:  # noqa
        return '[rt_export] WARN file:// bundle NOT rebuilt (%s): run  python3 -I %s <page folder>  by hand' % (e, tool)
