"""Porous membrane wall as real geometry: a noise iso-surface meshed by geometry nodes.

A smooth Perlin field thresholded near its median is a bicontinuous 'spinodal' sponge, which is
what phase separation of a polymer solution produces. Pore size follows the wall coordinate w
(0 = lumen surface, 1 = outer surface): fine and dense at the lumen-side skin, largest in the
middle, finer again toward the outer surface (as on the deck SEM). Everything is a function of
position, so each frame is reproducible on its own.

Modes
  'halftube' : hollow fibre along X, radii ri..ro, only the half y >= 0 (cut lengthwise, the cut
               face looks toward -Y, i.e. at the camera).
  'ring'     : short fibre segment along X, x in [-length/2, 0]; its end face at x = 0 is a cut.
  'slab'     : wall section: x from -W/2 (outer surface, bath side) to +W/2 (lumen side), y from
               0 (front cut face) to depth, z from -H/2..H/2. Phase-inversion growth: two fronts
               start at both surfaces and meet; material ahead of them is homogeneous dope.

Group inputs set per frame (modifier sockets by name, see set_input):
  front_l, front_r : slab growth fronts in w units (front_l from the outer side, front_r from
                     the lumen side); 1.0 / 1.0 = fully coagulated.
"""
import math

import bpy


class G:
    """Tiny expression helper for building geometry-node math."""

    def __init__(self, ng):
        self.ng = ng
        self.N = ng.nodes
        self.L = ng.links

    def _sock(self, v):
        return v

    def math(self, op, a, b=None, c=None):
        n = self.N.new('ShaderNodeMath')
        n.operation = op
        for i, v in enumerate((a, b, c)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = float(v)
            else:
                self.L.new(v, n.inputs[i])
        return n.outputs[0]

    def add(self, a, b): return self.math('ADD', a, b)
    def sub(self, a, b): return self.math('SUBTRACT', a, b)
    def mul(self, a, b): return self.math('MULTIPLY', a, b)
    def div(self, a, b): return self.math('DIVIDE', a, b)
    def mn(self, a, b): return self.math('MINIMUM', a, b)
    def mx(self, a, b): return self.math('MAXIMUM', a, b)
    def sqrt(self, a): return self.math('SQRT', a)
    def absf(self, a): return self.math('ABSOLUTE', a)

    def smooth(self, e0, e1, x):
        """smoothstep from e0..e1 (scalars) of socket x."""
        n = self.N.new('ShaderNodeMapRange')
        n.interpolation_type = 'SMOOTHSTEP'
        n.clamp = True
        self.L.new(x, n.inputs['Value'])
        n.inputs['From Min'].default_value = e0
        n.inputs['From Max'].default_value = e1
        return n.outputs['Result']

    def maprange(self, x, a0, a1, b0, b1):
        n = self.N.new('ShaderNodeMapRange')
        n.clamp = True
        self.L.new(x, n.inputs['Value'])
        for k, v in (('From Min', a0), ('From Max', a1), ('To Min', b0), ('To Max', b1)):
            if isinstance(v, (int, float)):
                n.inputs[k].default_value = v
            else:
                self.L.new(v, n.inputs[k])
        return n.outputs['Result']

    def mix(self, a, b, t):
        # a + (b - a) * t
        return self.add(a, self.mul(self.sub(b, a), t))

    def noise(self, vec, scale, detail=1.0, rough=0.5, distortion=0.0, offset=(0, 0, 0)):
        n = self.N.new('ShaderNodeTexNoise')
        n.noise_dimensions = '3D'
        vm = self.N.new('ShaderNodeVectorMath')
        vm.operation = 'ADD'
        self.L.new(vec, vm.inputs[0])
        vm.inputs[1].default_value = offset
        self.L.new(vm.outputs[0], n.inputs['Vector'])
        n.inputs['Scale'].default_value = scale
        n.inputs['Detail'].default_value = detail
        n.inputs['Roughness'].default_value = rough
        n.inputs['Distortion'].default_value = distortion
        return n.outputs['Fac']

    def sep(self, vec):
        n = self.N.new('ShaderNodeSeparateXYZ')
        self.L.new(vec, n.inputs[0])
        return n.outputs['X'], n.outputs['Y'], n.outputs['Z']


def _input(ng, name, default, typ='NodeSocketFloat'):
    s = ng.interface.new_socket(name, in_out='INPUT', socket_type=typ)
    s.default_value = default
    return s


def set_input(ob, name, value):
    mod = ob.modifiers['sponge']
    ng = mod.node_group
    for item in ng.interface.items_tree:
        if getattr(item, 'in_out', None) == 'INPUT' and item.name == name:
            getattr(mod.properties.inputs, item.identifier).value = value
            ob.update_tag()
            return
    raise KeyError(name)


def sponge_object(name, coll, mat, mode='halftube', ri=0.6, ro=1.0, length=4.0, W=2.0, H=2.0, depth=0.6,
                  voxel=0.015, scale_fine=22.0, scale_coarse=9.0, iso_mid=0.47, iso_skin=0.64,
                  iso_out=0.50, skin_w=0.10, out_w=0.22, detail=1.5, seed=0.0, cut_rough=0.02,
                  growth=False, x0=None, x1=None):
    """Create the sponge object. Units: world. Returns the object (mesh is generated by GN)."""
    me = bpy.data.meshes.new(name)
    ob = bpy.data.objects.new(name, me)
    coll.objects.link(ob)
    me.materials.append(mat)
    ng = bpy.data.node_groups.new(name + '_sponge', 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    _input(ng, 'front_l', 1.0)
    _input(ng, 'front_r', 1.0)
    _input(ng, 'band', 0.12)
    g = G(ng)
    N, L = ng.nodes, ng.links
    gi = N.new('NodeGroupInput')
    go = N.new('NodeGroupOutput')

    def field():
        pos = N.new('GeometryNodeInputPosition').outputs[0]
        x, y, z = g.sep(pos)
        if mode in ('halftube', 'ring'):
            r = g.sqrt(g.add(g.mul(y, y), g.mul(z, z)))
            w = g.maprange(r, ri, ro, 0.0, 1.0)
            inside = g.mn(g.sub(r, ri), g.sub(ro, r))
            if mode == 'halftube':
                cutn = g.mul(g.sub(g.noise(pos, 30.0, 2.0, offset=(seed, 0, 0)), 0.5), cut_rough)
                inside = g.mn(inside, g.add(y, cutn))
                inside = g.mn(inside, g.sub(length / 2, g.absf(x)))
            else:
                cutn = g.mul(g.sub(g.noise(pos, 30.0, 2.0, offset=(seed, 0, 0)), 0.5), cut_rough)
                inside = g.mn(inside, g.sub(cutn, x))
                inside = g.mn(inside, g.add(x, length))
        else:  # slab: x = -W/2 outer (w=1) .. +W/2 lumen (w=0)
            w = g.maprange(x, W / 2, -W / 2, 0.0, 1.0)
            cutn = g.mul(g.sub(g.noise(pos, 30.0, 2.0, offset=(seed, 0, 0)), 0.5), cut_rough)
            inside = g.mn(g.sub(W / 2, g.absf(x)), g.add(y, cutn))
            inside = g.mn(inside, g.sub(depth, y))
            inside = g.mn(inside, g.sub(H / 2, g.absf(z)))
        nf = g.noise(pos, scale_fine, detail, 0.55, offset=(seed, 1.7, 3.1))
        nc = g.noise(pos, scale_coarse, detail, 0.55, offset=(seed + 5.3, 2.2, 0.4))
        mid = g.mul(g.smooth(0.06, 0.38, w), g.sub(1.0, g.smooth(0.62, 0.95, w)))
        n = g.mix(nf, nc, mid)
        skin = g.sub(1.0, g.smooth(0.0, skin_w, w))
        outer = g.smooth(1.0 - out_w, 1.0, w)
        iso = g.add(g.add(iso_mid, g.mul(skin, iso_skin - iso_mid)), g.mul(outer, iso_out - iso_mid))
        dens = g.mul(g.sub(iso, n), 4.0)
        coag = None
        if growth:
            # coag = 1 behind either front: from the outer side (w > 1 - front_l) or lumen side (w < front_r)
            band = gi.outputs['band']
            cl = g.maprange(w, g.sub(g.sub(1.0, gi.outputs['front_l']), band), g.sub(1.0, gi.outputs['front_l']), 0.0, 1.0)
            cr = g.maprange(w, gi.outputs['front_r'], g.add(gi.outputs['front_r'], band), 1.0, 0.0)
            coag = g.mx(cl, cr)
            dens = g.mix(1.0, dens, coag)
        return g.mn(dens, g.mul(inside, 40.0)), w, coag

    dens, _, _ = field()
    if mode == 'halftube':
        bmin, bmax = (-length / 2 - 0.02, -0.03, -ro - 0.02), (length / 2 + 0.02, ro + 0.02, ro + 0.02)
    elif mode == 'ring':
        bmin, bmax = (-length - 0.02, -ro - 0.02, -ro - 0.02), (0.03, ro + 0.02, ro + 0.02)
    else:
        bmin, bmax = (-W / 2 - 0.02, -0.03, -H / 2 - 0.02), (W / 2 + 0.02, depth + 0.02, H / 2 + 0.02)
    vc = N.new('GeometryNodeVolumeCube')
    L.new(dens, vc.inputs['Density'])
    vc.inputs['Background'].default_value = -1.0
    vc.inputs['Min'].default_value = bmin
    vc.inputs['Max'].default_value = bmax
    for ax, i in (('X', 0), ('Y', 1), ('Z', 2)):
        vc.inputs['Resolution ' + ax].default_value = max(4, int(math.ceil((bmax[i] - bmin[i]) / voxel)))
    v2m = N.new('GeometryNodeVolumeToMesh')
    L.new(vc.outputs[0], v2m.inputs['Volume'])
    try:
        v2m.inputs['Resolution Mode'].default_value = 'Grid'
    except Exception:
        v2m.resolution_mode = 'GRID'
    v2m.inputs['Threshold'].default_value = 0.0
    v2m.inputs['Adaptivity'].default_value = 0.0
    sm = N.new('GeometryNodeSetShadeSmooth')
    L.new(v2m.outputs[0], sm.inputs[0])
    cur = sm.outputs[0]
    # per-vertex attributes for shading: w (wall coordinate) and coag (0 dope .. 1 polymer)
    _, w2, coag2 = field()
    st = N.new('GeometryNodeStoreNamedAttribute')
    st.data_type = 'FLOAT'
    st.inputs['Name'].default_value = 'w'
    L.new(cur, st.inputs['Geometry'])
    L.new(w2, st.inputs['Value'])
    cur = st.outputs[0]
    if growth:
        st2 = N.new('GeometryNodeStoreNamedAttribute')
        st2.data_type = 'FLOAT'
        st2.inputs['Name'].default_value = 'coag'
        L.new(cur, st2.inputs['Geometry'])
        L.new(coag2, st2.inputs['Value'])
        cur = st2.outputs[0]
    smat = N.new('GeometryNodeSetMaterial')
    smat.inputs['Material'].default_value = mat
    L.new(cur, smat.inputs[0])
    L.new(smat.outputs[0], go.inputs[0])
    mod = ob.modifiers.new('sponge', 'NODES')
    mod.node_group = ng
    return ob


def mat_membrane(name, dope=False, fade_axis=None, fade_range=None, tint=(0.80, 0.805, 0.79), ao_dist=0.12, skin_pores=0.0):
    """Off-white PES polymer. Optional: mix toward translucent amber dope by attribute 'coag';
    optional soft alpha fade along an object axis (fade_axis 'X'/'Y'/'Z', fade_range (a0, a1, b0, b1):
    opaque between a1..b0, transparent beyond a0 / b1)."""
    from . import common as C
    mat = bpy.data.materials.new(name)
    nt, N, L = C._nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    # crevices of the sponge go dark (pores read as dark holes in a light matrix, as in SEM)
    ao = N.new('ShaderNodeAmbientOcclusion')
    ao.samples = 8
    ao.inputs['Distance'].default_value = ao_dist
    aop = N.new('ShaderNodeMath'); aop.operation = 'POWER'; aop.inputs[1].default_value = 1.6
    L.new(ao.outputs['AO'], aop.inputs[0])
    aom = N.new('ShaderNodeMapRange')
    aom.inputs['To Min'].default_value = 0.06
    L.new(aop.outputs[0], aom.inputs['Value'])
    cm = N.new('ShaderNodeMix'); cm.data_type = 'RGBA'; cm.blend_type = 'MULTIPLY'
    cm.inputs['Factor'].default_value = 1.0
    cm.inputs['A'].default_value = (*tint, 1)
    L.new(aom.outputs[0], cm.inputs['B'])
    col = cm.outputs['Result']
    if skin_pores:
        # round surface pores on the lumen skin (w < 0.06) and the outer surface (w > 0.94)
        tc0 = N.new('ShaderNodeTexCoord')
        vo = N.new('ShaderNodeTexVoronoi')
        vo.feature = 'F1'
        vo.inputs['Scale'].default_value = skin_pores
        vo.inputs['Randomness'].default_value = 0.9
        L.new(tc0.outputs['Object'], vo.inputs['Vector'])
        rr = N.new('ShaderNodeMapRange')          # pore radius 0.10..0.26 of the cell
        rr.inputs['To Min'].default_value = 0.10
        rr.inputs['To Max'].default_value = 0.26
        sepc = N.new('ShaderNodeSeparateColor')
        L.new(vo.outputs['Color'], sepc.inputs[0])
        L.new(sepc.outputs[0], rr.inputs['Value'])
        dd = N.new('ShaderNodeMath'); dd.operation = 'SUBTRACT'
        L.new(vo.outputs['Distance'], dd.inputs[0]); L.new(rr.outputs[0], dd.inputs[1])
        hole = N.new('ShaderNodeMapRange'); hole.interpolation_type = 'SMOOTHSTEP'
        hole.inputs['From Min'].default_value = 0.03; hole.inputs['From Max'].default_value = -0.02
        L.new(dd.outputs[0], hole.inputs['Value'])
        wa = N.new('ShaderNodeAttribute'); wa.attribute_name = 'w'
        sk = N.new('ShaderNodeMapRange'); sk.interpolation_type = 'SMOOTHSTEP'
        sk.inputs['From Min'].default_value = 0.07; sk.inputs['From Max'].default_value = 0.035
        L.new(wa.outputs['Fac'], sk.inputs['Value'])
        ou = N.new('ShaderNodeMapRange'); ou.interpolation_type = 'SMOOTHSTEP'
        ou.inputs['From Min'].default_value = 0.93; ou.inputs['From Max'].default_value = 0.965
        L.new(wa.outputs['Fac'], ou.inputs['Value'])
        mxs = N.new('ShaderNodeMath'); mxs.operation = 'MAXIMUM'
        L.new(sk.outputs[0], mxs.inputs[0]); L.new(ou.outputs[0], mxs.inputs[1])
        hm = N.new('ShaderNodeMath'); hm.operation = 'MULTIPLY'
        L.new(hole.outputs[0], hm.inputs[0]); L.new(mxs.outputs[0], hm.inputs[1])
        pm = N.new('ShaderNodeMix'); pm.data_type = 'RGBA'
        L.new(hm.outputs[0], pm.inputs['Factor'])
        L.new(col, pm.inputs['A'])
        pm.inputs['B'].default_value = (0.025, 0.026, 0.03, 1)
        col = pm.outputs['Result']
        bmp = N.new('ShaderNodeBump'); bmp.inputs['Strength'].default_value = 0.5; bmp.inputs['Distance'].default_value = 0.004
        L.new(hm.outputs[0], bmp.inputs['Height'])
        bmp.invert = True
        L.new(bmp.outputs[0], p.inputs['Normal'])
    L.new(col, p.inputs['Base Color'])
    p.inputs['Roughness'].default_value = 0.48
    p.inputs['Specular IOR Level'].default_value = 0.45
    p.inputs['Sheen Weight'].default_value = 0.3
    p.inputs['Sheen Roughness'].default_value = 0.4
    p.inputs['Subsurface Weight'].default_value = 0.0
    p.inputs['Subsurface Radius'].default_value = (1.0, 0.9, 0.8)
    p.inputs['Subsurface Scale'].default_value = 0.01
    shader = p.outputs[0]
    if dope:
        d = N.new('ShaderNodeBsdfPrincipled')
        d.inputs['Base Color'].default_value = (0.80, 0.36, 0.05, 1)
        d.inputs['Roughness'].default_value = 0.15
        d.inputs['Coat Weight'].default_value = 0.6
        d.inputs['Subsurface Weight'].default_value = 0.6
        d.inputs['Subsurface Radius'].default_value = (1.0, 0.45, 0.12)
        d.inputs['Subsurface Scale'].default_value = 0.08
        at = N.new('ShaderNodeAttribute')
        at.attribute_name = 'coag'
        mix = N.new('ShaderNodeMixShader')
        L.new(at.outputs['Fac'], mix.inputs['Fac'])
        L.new(d.outputs[0], mix.inputs[1])
        L.new(shader, mix.inputs[2])
        shader = mix.outputs[0]
    if fade_axis:
        tc = N.new('ShaderNodeTexCoord')
        sp = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sp.inputs[0])
        a0, a1, b0, b1 = fade_range
        m1 = N.new('ShaderNodeMapRange'); m1.interpolation_type = 'SMOOTHSTEP'
        m1.inputs['From Min'].default_value = a0; m1.inputs['From Max'].default_value = a1
        m2 = N.new('ShaderNodeMapRange'); m2.interpolation_type = 'SMOOTHSTEP'
        m2.inputs['From Min'].default_value = b1; m2.inputs['From Max'].default_value = b0
        L.new(sp.outputs[fade_axis], m1.inputs['Value'])
        L.new(sp.outputs[fade_axis], m2.inputs['Value'])
        mm = N.new('ShaderNodeMath'); mm.operation = 'MINIMUM'
        L.new(m1.outputs[0], mm.inputs[0]); L.new(m2.outputs[0], mm.inputs[1])
        tr = N.new('ShaderNodeBsdfTransparent')
        mx = N.new('ShaderNodeMixShader')
        L.new(mm.outputs[0], mx.inputs['Fac'])
        L.new(tr.outputs[0], mx.inputs[1])
        L.new(shader, mx.inputs[2])
        shader = mx.outputs[0]
    L.new(shader, out.inputs['Surface'])
    return mat
