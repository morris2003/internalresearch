"""Shot 'wind' - stage 4: the formed fibres leave the bath over a guide roller and wind onto the
take-up wheel (composition after the deck photo: dark spoked wheel, white fibre layers, yellow
tape bands). Washing in the long bath is generic practice and is not shown in detail.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

R_DRUM = 0.86
W = 1.0
FLOOR_Z = -1.35


class WindShot(C.Shot):
    exposure = 0.1

    def __init__(self, coll):
        super().__init__(coll)
        # pass 2: flanges are graphite-grey brushed metal (were near-black and caught the violet rim)
        flange_mat = self.mat_flange()
        steel = C.mat_steel('Wind steel', rough=0.2, aniso=0.6)
        self.m_fibre_layer = self.mat_wound()
        self.wheel = C.new_empty('W wheel', coll)
        self.wheel.location = (0, 0, 0)
        drum = C.tube_mesh('W drum', R_DRUM, R_DRUM - 0.2, W, coll, self.m_fibre_layer, seg=128)
        drum.parent = self.wheel
        self.flanges = []
        for i, x in enumerate((-W / 2 - 0.03, W / 2 + 0.03)):
            fl = C.tube_mesh('W flange%d' % i, 1.08, 0.16, 0.05, coll, flange_mat, seg=128)
            fl.location = (x, 0, 0)
            fl.parent = self.wheel
            self.flanges.append(fl)
        # yellow tape bands
        tape = C.mat_solid('Tape yellow', (0.95, 0.62, 0.02), rough=0.45)
        for i, x in enumerate((-0.3, 0.12)):
            tp = C.tube_mesh('W tape%d' % i, R_DRUM + 0.006, R_DRUM - 0.01, 0.07, coll, tape, seg=128)
            tp.location = (x, 0, 0)
            tp.parent = self.wheel
        axle = C.tube_mesh('W axle', 0.09, 0.0, W + 0.6, coll, steel, seg=32)
        self.hardware = [axle]
        # stand
        for x in (-W / 2 - 0.25, W / 2 + 0.25):
            post = C.tube_mesh('W post', 0.05, 0.0, 1.35, coll, steel, seg=20, axis='Z')
            post.location = (x, 0, FLOOR_Z + 0.67)
            self.hardware.append(post)
        # guide roller (front, low)
        self.roller = C.tube_mesh('W roller', 0.11, 0.0, W + 0.3, coll, steel, seg=48)
        self.roller.location = (0, -1.25, -0.75)
        # fibres: from the bath (lower front, fading) over the roller to the top of the drum
        self.m_fib = C.mat_flow_tube('Running fibre', (0.85, 0.86, 0.84), strength=0.15, pulses=10.0,
                                     fade_start=True, fade_end=False)
        self.fibres = []
        for i in range(5):
            x = -0.28 + 0.14 * i
            pts = [Vector((x, -3.2, -1.25)), Vector((x, -2.2, -0.98)), Vector((x, -1.36, -0.66)),
                   Vector((x, -1.18, -0.62)), Vector((x, -0.86, -0.05)), Vector((x, -0.45, 0.70)),
                   Vector((x, 0.0, R_DRUM + 0.006))]
            ob, _ = C.sweep_tube('W fibre%d' % i, coll, pts, 0.011, self.m_fib, seg=10, n_per=10)
            self.fibres.append(ob)
        fl = C.shadow_floor(coll, FLOOR_Z, size=60, name='W_floor')
        rig = C.studio_rig(coll, (0, -0.3, 0), 1.0, k=0.5, prefix='W_', rot_z=-35.0, rims=True)
        C.contact_shadow(coll, fl, (0, -0.3, 0), height=3.4, spot_w=2200.0, lift_w=3500.0, cone=90)
        # keep the coloured rim lights off the flanges (they also keep ignoring the floor)
        no_rim = bpy.data.collections.new('W_NotFloorNotFlange')
        for ob in [fl] + self.flanges + self.hardware:
            no_rim.objects.link(ob)
        for co in no_rim.collection_objects:
            co.light_linking.link_state = 'EXCLUDE'
        for key in ('cyan', 'violet'):
            rig[key].light_linking.receiver_collection = no_rim
        # a soft neutral light that only the flanges see, so their outer faces read graphite grey
        only_fl = bpy.data.collections.new('W_OnlyFlanges')
        for ob in self.flanges:
            only_fl.objects.link(ob)
        for co in only_fl.collection_objects:
            co.light_linking.link_state = 'INCLUDE'
        ff = C.area_light('W_FlangeFill', coll, (4.3, -3.2, 2.4), (0.5, 0.0, 0.0), 3.0, 3.0, 170.0,
                          (0.97, 0.98, 1.0), spread=120)
        ff.light_linking.receiver_collection = only_fl
        self.cam = C.new_camera('W_Cam', coll, 50)
        self.K = [
            (63, ((0.1, -0.5, -0.05), 40.0, 16.0, 7.6, 50.0)),
            (72, ((0.05, -0.5, -0.05), 32.0, 10.0, 6.9, 50.0)),
            (82, ((0.0, -0.4, -0.05), 26.0, 8.0, 6.6, 50.0)),
        ]

    def mat_flange(self):
        """Graphite-grey brushed metal, brushed concentrically around the axle (object X)."""
        mat = bpy.data.materials.new('Flange graphite')
        nt, N, L = C._nodes(mat)
        out = N.new('ShaderNodeOutputMaterial')
        p = N.new('ShaderNodeBsdfPrincipled')
        p.inputs['Base Color'].default_value = (0.17, 0.175, 0.18, 1)
        p.inputs['Metallic'].default_value = 0.6
        p.inputs['Roughness'].default_value = 0.34
        p.inputs['Anisotropic'].default_value = 0.55
        tg = N.new('ShaderNodeTangent')
        tg.direction_type = 'RADIAL'
        tg.axis = 'X'
        L.new(tg.outputs[0], p.inputs['Tangent'])
        # fine concentric brushing marks
        tc = N.new('ShaderNodeTexCoord')
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        cyz = N.new('ShaderNodeCombineXYZ')
        L.new(sep.outputs['Y'], cyz.inputs['X']); L.new(sep.outputs['Z'], cyz.inputs['Y'])
        ln = N.new('ShaderNodeVectorMath'); ln.operation = 'LENGTH'
        L.new(cyz.outputs[0], ln.inputs[0])
        nz = N.new('ShaderNodeTexNoise')
        nz.noise_dimensions = '1D'
        nz.inputs['Scale'].default_value = 140.0
        nz.inputs['Detail'].default_value = 4.0
        L.new(ln.outputs['Value'], nz.inputs['W'])
        cr = N.new('ShaderNodeMapRange')
        cr.inputs['To Min'].default_value = 0.27; cr.inputs['To Max'].default_value = 0.40
        L.new(nz.outputs['Fac'], cr.inputs['Value'])
        L.new(cr.outputs[0], p.inputs['Roughness'])
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = 0.12
        bp.inputs['Distance'].default_value = 0.002
        L.new(nz.outputs['Fac'], bp.inputs['Height'])
        L.new(bp.outputs[0], p.inputs['Normal'])
        L.new(p.outputs[0], out.inputs['Surface'])
        return mat

    def mat_wound(self):
        """White fibre layers with fine circumferential grooves (object X = axle)."""
        mat = bpy.data.materials.new('Wound fibre')
        nt, N, L = C._nodes(mat)
        out = N.new('ShaderNodeOutputMaterial')
        p = N.new('ShaderNodeBsdfPrincipled')
        p.inputs['Base Color'].default_value = (0.86, 0.865, 0.85, 1)
        p.inputs['Roughness'].default_value = 0.45
        p.inputs['Sheen Weight'].default_value = 0.5
        tc = N.new('ShaderNodeTexCoord')
        sep = N.new('ShaderNodeSeparateXYZ')
        L.new(tc.outputs['Object'], sep.inputs[0])
        w = N.new('ShaderNodeTexWave')
        w.wave_type = 'BANDS'
        w.inputs['Scale'].default_value = 1.0
        w.inputs['Distortion'].default_value = 1.5
        mp = N.new('ShaderNodeCombineXYZ')
        mm = N.new('ShaderNodeMath'); mm.operation = 'MULTIPLY'; mm.inputs[1].default_value = 60.0
        L.new(sep.outputs['X'], mm.inputs[0])
        L.new(mm.outputs[0], mp.inputs['X'])
        L.new(mp.outputs[0], w.inputs['Vector'])
        bp = N.new('ShaderNodeBump'); bp.inputs['Strength'].default_value = 0.25; bp.inputs['Distance'].default_value = 0.004
        L.new(w.outputs['Fac'], bp.inputs['Height'])
        L.new(bp.outputs[0], p.inputs['Normal'])
        L.new(p.outputs[0], out.inputs['Surface'])
        return mat

    def apply(self, f):
        self.wheel.rotation_euler = (-f * 0.09, 0, 0)
        self.roller.rotation_euler = (-f * 0.7, 0, 0)
        C.set_ctrl(self.m_fib, 'CTRL_t', f * 0.6)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, glb=None, **kw):
    return WindShot(coll)
