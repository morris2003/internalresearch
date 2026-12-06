"""Stewart platform (hexapod) after the GSS-100-DH photo (tile H), solved per frame (mm under a root).

Base plate d 180 x 18, top plate d 150 x 14 (satin bead-blasted stainless), overall height 175.
Top plate: d 64 centre hole, 12 holes d 5 at r 62, 6 holes d 8 at r 50. Six legs in three pairs
(6-6 layout): base joints r 72 at 0/120/240 +- 10 deg, top joints r 60 rotated 60 deg. Each leg: lower
black motor body d 26, upper brushed-silver sleeve d 30 that slides on it (telescoping), steel clevis
joints with a visible bearing ring at both ends. Two grey cables leave the base side and fade out.
pose(dz, rz): top plate lifted dz mm and turned rz degrees -> joint positions -> legs re-aimed.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

H_BASE, H_TOP = 18.0, 14.0
Z_TOP = 175.0 - H_TOP          # underside of the top plate
ZB, ZT = H_BASE + 9.0, Z_TOP - 9.0   # joint centres
L_MOTOR, L_SLEEVE = 82.0, 62.0


def plate(name, coll, parent, mat, r_out, r_in, z0, z1, holes):
    """Round plate (ring) with through holes [(r, angle0_deg, n, d)] cut by a boolean."""
    ob = C.lathe(name, [(r_in, z0), (r_out - 1.2, z0), (r_out, z0 + 1.2), (r_out, z1 - 1.2), (r_out - 1.2, z1),
                        (r_in, z1)], coll, mat, seg=128, closed=True, sharp=30)
    if holes:
        cb = bmesh.new()
        for (rr, a0, n, d) in holes:
            for k in range(n):
                a = math.radians(a0 + 360.0 * k / n)
                bmesh.ops.create_cone(cb, cap_ends=True, segments=20, radius1=d / 2, radius2=d / 2, depth=(z1 - z0) * 3,
                                      matrix=Matrix.Translation((rr * math.cos(a), rr * math.sin(a), (z0 + z1) / 2)))
        cme = bpy.data.meshes.new(name + '_cut')
        cb.to_mesh(cme)
        cb.free()
        cut = bpy.data.objects.new(name + '_cut', cme)
        coll.objects.link(cut)
        mod = ob.modifiers.new('holes', 'BOOLEAN')
        mod.operation = 'DIFFERENCE'
        mod.solver = 'EXACT'
        mod.object = cut
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(ob.evaluated_get(dg))
        ob.modifiers.remove(mod)
        old = ob.data
        ob.data = new
        bpy.data.meshes.remove(old)
        bpy.data.objects.remove(cut)
        bpy.data.meshes.remove(cme)
        for p in new.polygons:
            p.use_smooth = True
        new.set_sharp_from_angle(angle=math.radians(30))
    C.parent_keep(ob, parent)
    return ob


class Hexapod:
    def __init__(self, coll, M, root):
        self.coll, self.root = coll, root
        bead = C.mat_pbr('Bead-blasted stainless', (0.58, 0.59, 0.60), metal=1.0, rough=0.35, rough_var=0.04,
                         noise_scale=2.0, bump=0.05, bump_dist=0.05)
        sleeve = C.mat_pbr('Brushed silver sleeve', (0.70, 0.71, 0.72), metal=1.0, rough=0.22, rough_var=0.04,
                           stretch=(40.0, 40.0, 1.0), noise_scale=0.3, aniso=0.5)
        self.parts = []
        self.parts.append(plate('hex_base', coll, root, bead, 90.0, 20.0, 0.0, H_BASE, [(80.0, 15.0, 6, 7.0)]))
        self.top_e = C.parent_keep(C.new_empty('hex_top_e', coll), root)
        self.parts.append(plate('hex_top', coll, self.top_e, bead, 75.0, 32.0, Z_TOP, Z_TOP + H_TOP,
                                [(62.0, 15.0, 12, 5.0), (50.0, 0.0, 6, 8.0)]))
        # joints
        self.B, self.T = [], []
        for k in range(3):
            for s in (-1, 1):
                ab = math.radians(120 * k + 10 * s)
                at = math.radians(120 * k + 60 * s - 10 * s) if s > 0 else math.radians(120 * k - 50)
                if s > 0:
                    at = math.radians(120 * k + 50)
                self.B.append(Vector((72 * math.cos(ab), 72 * math.sin(ab), ZB)))
                self.T.append(Vector((60 * math.cos(at), 60 * math.sin(at), ZT)))
        self.legs = []
        for i in range(6):
            le = {}
            # lower: motor body (black) with a steel collar, from the base joint along the leg
            e_lo = C.parent_keep(C.new_empty('leg%d_lo' % i, coll), root)
            C.cyl('leg%d_motor' % i, 13.0, L_MOTOR, (0, 0, 8 + L_MOTOR / 2), 'Z', M['black_satin'], coll, verts=40, parent=e_lo, bevel=1.0)
            C.cyl('leg%d_band' % i, 13.4, 4.0, (0, 0, 8 + L_MOTOR - 14), 'Z', M['steel'], coll, verts=40, parent=e_lo)
            C.cyl('leg%d_band2' % i, 13.4, 3.0, (0, 0, 8 + 22), 'Z', M['steel'], coll, verts=40, parent=e_lo)
            # clevis at the base joint
            self._joint('leg%d_jb' % i, e_lo, M, up=True)
            e_hi = C.parent_keep(C.new_empty('leg%d_hi' % i, coll), root)
            C.cyl('leg%d_sleeve' % i, 15.0, L_SLEEVE, (0, 0, -8 - L_SLEEVE / 2), 'Z', sleeve, coll, verts=48, parent=e_hi, bevel=1.0)
            for hz in (-8 - 18, -8 - 30):
                C.cyl('leg%d_hole%.0f' % (i, hz), 2.2, 31.0, (0, 0, hz), 'X', M['black_satin'], coll, verts=12, parent=e_hi)
            self._joint('leg%d_jt' % i, e_hi, M, up=False)
            le['lo'], le['hi'] = e_lo, e_hi
            self.legs.append(le)
        # joint brackets on the plates
        for i, b in enumerate(self.B):
            C.box('hex_bb%d' % i, (14, 14, 9), (b.x, b.y, H_BASE + 4.5), M['steel'], coll, bevel=1.0, parent=root)
        for i, t in enumerate(self.T):
            C.box('hex_tb%d' % i, (14, 14, 9), (t.x, t.y, Z_TOP - 4.5), M['steel'], coll, bevel=1.0, parent=self.top_e)
        # two grey cables leaving the base side, fading out
        cab = C.mat_fade_u(C.mat_pbr('Cable grey', (0.34, 0.35, 0.37), rough=0.5), 0.3, 0.75, invert=True)
        relief = M['black_satin']
        for k, (a, dz) in enumerate(((-118.0, 6.0), (-104.0, 11.0))):
            ar = math.radians(a)
            p0 = Vector((90 * math.cos(ar), 90 * math.sin(ar), dz))
            out = Vector((math.cos(ar), math.sin(ar), 0))
            pts = [p0, p0 + out * 18, p0 + out * 45 + Vector((0, 0, -dz + 4)), p0 + out * 85 + Vector((-25 + 10 * k, 0, -dz + 4)),
                   p0 + out * 130 + Vector((-50 + 20 * k, 0, -dz + 4))]
            ob, _ = C.sweep_tube('hex_cable%d' % k, coll, pts, 3.2, cab, seg=16, n_per=10)
            C.parent_keep(ob, root)
            rl = C.cyl('hex_relief%d' % k, 4.6, 14.0, tuple(p0 + out * 6), 'Z', relief, coll, verts=20, parent=root)
            rl.rotation_euler = (0, math.pi / 2, ar)

    def _joint(self, name, parent, M, up):
        z = 0.0
        C.box(name + '_fork', (16, 10, 12), (0, 0, z + (6 if up else -6)), M['steel'], self.coll, bevel=1.2, parent=parent)
        C.torus(name + '_ring', 6.0, 1.6, (0, 0, z), 'X', M['chrome'], self.coll, major=32, minor=10, parent=parent)
        C.cyl(name + '_pin', 3.2, 18.0, (0, 0, z), 'X', M['steel'], self.coll, verts=16, parent=parent)

    def pose(self, dz, rz):
        R = Matrix.Rotation(math.radians(rz), 4, 'Z')
        self.top_e.matrix_basis = Matrix.Translation((0, 0, dz)) @ R
        for i, le in enumerate(self.legs):
            b = self.B[i]
            t = (Matrix.Translation((0, 0, dz)) @ R) @ self.T[i]
            d = (t - b).normalized()
            q = d.to_track_quat('Z', 'X')
            le['lo'].matrix_basis = Matrix.Translation(b) @ q.to_matrix().to_4x4()
            le['hi'].matrix_basis = Matrix.Translation(t) @ q.to_matrix().to_4x4()
