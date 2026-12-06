"""Shot 'ext' (S1): the Tx FAU Aligner exterior (tile A), metres, floor z = 0, front toward -Y.

White powder-coated cabinet 1.15 W x 1.00 D, body z 0.11-1.85 on 4 casters + 4 levelling feet; front:
kick band, lower door with two black recessed pulls, plain band with one seam, big window (0.80 x 0.62,
r 0.04, rubber gasket, tinted glass recessed 20 mm, closed dark interior box behind it with the bench
from s2_bench at real size), header with unlit indicators and a red stop button on a white collar.
Right front corner: a white post with two stacked monitors (one plain colour each) and a keyboard tray.
ONE green signal lamp on a thin post on the top right-front corner. No logo, no text, no screen content.
Animate: f2-5 lamp + green indicator on; f3-6 monitors' plain glow; f4-8 interior strip + light on;
f6-15 homing move inside (X carriage 40 mm out and back, Z 20 mm up).
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C
from stages import s2_bench as B

W, D = 1.15, 1.00
Z0, Z1 = 0.11, 1.85
YF = -D / 2                      # front face
WIN = (-0.02, 0.84, 1.46, 0.80)  # centre x, z0, z1, width
LAMP = (0.50, -0.42)


PUSH_END = 20                    # the ext push ends here (window ~26 % of the width from f19)
WIN_FRAC = 0.24                  # window width / frame width at the end of the push (machine + lamp fit 0.05-0.95)
BENCH_SCALE = 0.0024             # interior bench (mm -> m), bench ~0.85 of the window width


def bench_root():
    """(location, scale) of the interior bench root (mm under it)."""
    cx, wz0 = WIN[0], WIN[1]
    # x: centred in the window AS SEEN from the push-end camera (az -22: the bench ~0.4 m behind the window plane
    # appears shifted left by parallax, so the root sits right of the window centre)
    return Vector((cx + 0.085, YF + 0.36, wz0 + 0.01 + 0.017)), BENCH_SCALE


def end_key(cam):
    """Final ext camera key (tgt, az, el, dist, lens): az -22, el 7, lens 50, the window WIN_FRAC of the frame
    width, target on the window's vertical line, its height chosen so the lamp top and the cabinet footprint sit
    at equal margins (both inside 0.05-0.95 of the height). Pure geometry (screen_xy on `cam`), no scene
    needed: s2_bench calls it to match the stack shot."""
    az, el, lens = -22.0, 7.0, 50.0
    cx, wz0, wz1, ww = WIN
    wl, wr = Vector((cx - ww / 2, YF, (wz0 + wz1) / 2)), Vector((cx + ww / 2, YF, (wz0 + wz1) / 2))
    low = [Vector((x, y, 0.0)) for x in (-W / 2, W / 2) for y in (YF, D / 2)]          # cabinet footprint (casters)
    top = [Vector((LAMP[0] + dx, LAMP[1] + dy, Z1 + 0.192)) for dx in (-0.024, 0.024) for dy in (-0.024, 0.024)]
    tz = (wz0 + wz1) / 2
    for _ in range(8):
        tgt = Vector((cx, YF, tz))
        lo, hi = 0.5, 30.0
        for _ in range(40):
            mid = (lo + hi) / 2
            C.place_camera(cam, tgt, az, el, mid, lens)
            w = C.screen_xy(cam, wr)[0] - C.screen_xy(cam, wl)[0]
            if w > WIN_FRAC:
                lo = mid
            else:
                hi = mid
        d = hi
        C.place_camera(cam, tgt, az, el, d, lens)
        vb = min(C.screen_xy(cam, p)[1] for p in low)        # v: fractions of the width, up
        vt = max(C.screen_xy(cam, p)[1] for p in top)
        # shift the target so (vt + vb) / 2 -> 0 (v per metre of target height ~ 1 / (frame width in m))
        fw = d * 36.0 / lens
        tz += (vt + vb) / 2 * fw
    return (tuple(tgt), az, el, d, lens)


def rrect(w, h, r, n=8):
    """Rounded rectangle outline points (x, z) centred at 0, counter-clockwise."""
    pts = []
    for cx, cz, a0 in ((w / 2 - r, h / 2 - r, 0), (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180), (w / 2 - r, -h / 2 + r, 270)):
        for i in range(n + 1):
            a = math.radians(a0 + 90.0 * i / n)
            pts.append((cx + r * math.cos(a), cz + r * math.sin(a)))
    return pts


def prism_y(bm, pts, y0, y1, cx=0.0, cz=0.0):
    f = [bm.verts.new((cx + x, y0, cz + z)) for x, z in pts]
    b = [bm.verts.new((cx + x, y1, cz + z)) for x, z in pts]
    bm.faces.new(f)
    bm.faces.new(list(reversed(b)))
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((f[i], f[j], b[j], b[i]))


def frame_y(name, coll, mat, outer, inner, y0, y1, cx, cz):
    """Flat frame (ring between two outlines with equal point counts) extruded along Y."""
    bm = bmesh.new()
    n = len(outer)
    fo = [bm.verts.new((cx + x, y0, cz + z)) for x, z in outer]
    fi = [bm.verts.new((cx + x, y0, cz + z)) for x, z in inner]
    bo = [bm.verts.new((cx + x, y1, cz + z)) for x, z in outer]
    bi = [bm.verts.new((cx + x, y1, cz + z)) for x, z in inner]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((fo[i], fo[j], fi[j], fi[i]))
        bm.faces.new((bi[i], bi[j], bo[j], bo[i]))
        bm.faces.new((fo[j], fo[i], bo[i], bo[j]))
        bm.faces.new((fi[i], fi[j], bi[j], bi[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    ob = C._bm_object(name, bm, mat, coll)
    for p in ob.data.polygons:
        p.use_smooth = True
    ob.data.set_sharp_from_angle(angle=math.radians(40))
    return ob


def mat_tint_glass(name, trans=0.45, gloss=0.10):
    """Window glass: deterministic grey transmission + a clear-coat-like reflection."""
    m = bpy.data.materials.new(name)
    nt, N, L = C._nodes(m)
    out = N.new('ShaderNodeOutputMaterial')
    gl = N.new('ShaderNodeBsdfGlossy')
    gl.inputs['Roughness'].default_value = 0.03
    fr = N.new('ShaderNodeFresnel')
    fr.inputs['IOR'].default_value = 1.52
    gcol = C.mnode(N, L, 'ADD', 0.04, C.mnode(N, L, 'MULTIPLY', fr.outputs[0], 0.9))
    cm = N.new('ShaderNodeCombineColor')
    for k in range(3):
        L.new(gcol, cm.inputs[k])
    L.new(cm.outputs[0], gl.inputs['Color'])
    tr = N.new('ShaderNodeBsdfTransparent')
    tr.inputs['Color'].default_value = (trans, trans * 1.01, trans * 1.03, 1)
    add = N.new('ShaderNodeAddShader')
    L.new(tr.outputs[0], add.inputs[0])
    L.new(gl.outputs[0], add.inputs[1])
    L.new(add.outputs[0], out.inputs['Surface'])
    return m


class ExtShot(C.Shot):
    exposure = -0.6

    def __init__(self, coll):
        super().__init__(coll)
        self.coll = coll
        M = B.materials()
        self.M = M
        M['white'] = C.mat_pbr('Powder white', (0.62, 0.64, 0.655), rough=0.42, spec=0.45, bump=0.03,
                               noise_scale=380.0, bump_dist=0.0015)
        M['white_dk'] = C.mat_pbr('Powder white shade', (0.48, 0.50, 0.52), rough=0.5)
        M['seam'] = C.mat_pbr('Seam', (0.05, 0.052, 0.056), rough=0.6)
        M['interior'] = C.mat_pbr('Interior satin grey', (0.03, 0.03, 0.032), rough=0.55, metal=0.2)
        M['rubber'] = C.mat_pbr('Rubber', (0.025, 0.025, 0.027), rough=0.7)
        M['glass_win'] = mat_tint_glass('Window glass')
        M['red'] = C.mat_pbr('Stop red', (0.55, 0.02, 0.02), rough=0.25, coat=0.8)
        M['ind'] = C.mat_pbr('Indicator dark', (0.02, 0.022, 0.025), rough=0.2, coat=1.0)
        self.m_ind_g = C.mat_pbr('Indicator green', (0.02, 0.06, 0.03), rough=0.15, coat=1.0, emission=(0.08, 0.85, 0.22), strength=0.0)
        self.m_lamp = C.mat_pbr('Lamp lens', (0.02, 0.09, 0.04), rough=0.12, coat=1.0, emission=(0.048, 0.76, 0.144), strength=0.0)
        self.m_halo = C.mat_glow_gauss('Lamp halo', core=(0.75, 1.0, 0.78), halo=(0.03, 0.70, 0.14), strength=2.6, sigma=0.36,
                                       core_sigma=0.10, alpha=0.75)
        self.m_screen = C.mat_pbr('Screen', (0.005, 0.006, 0.008), rough=0.06, coat=1.0, coat_rough=0.02,
                                  emission=(0.02, 0.06, 0.10), strength=0.0)
        self.m_strip = C.mat_emit('LED strip', (1.0, 0.93, 0.82), 3.0)
        self._cabinet()
        self._front()
        self._monitors()
        self._lamp()
        self._base()
        self._interior()
        # camera: fit the machine bbox (lamp, monitors, tray, casters) to 70 % -> 78 % of the frame height
        self.cam = C.new_camera('Cam_ext', coll, 50)
        self.cam.data.clip_start = 0.05
        sc = bpy.context.scene
        bpy.context.view_layer.update()
        pts = [Vector((x, y, z)) for x in (-W / 2 - 0.01, 0.92) for y in (-0.76, D / 2) for z in (0.0, 2.05)]
        # f0: the machine at ~77 % of the frame height (REVIEW1 item 14); f12 a slow drift (key 11 shows the
        # whole machine); f22 ends ON THE WINDOW: target = window centre, machine as large as fits inside the
        # 0.05-0.95 height band (<= 88 %), so the ext -> stack dissolve reads as 'into the window' (item 12)
        t0, d0 = C.fit_view(sc, self.cam, pts, (0, 0, 0.98), -30, 8, 50, 0.08)
        t1, d1 = C.fit_view(sc, self.cam, pts, (0, 0, 0.98), -27, 7.5, 50, 0.075)
        # REVIEW2 item 3: the push completes by f19-20 with the window at ~26 % of the frame width (machine bottom
        # inside the frame); the stack shot starts matched on the interior bench (s2_bench uses end_key())
        self.K = [(0, (t0, -30.0, 8.0, d0, 50.0)), (12, (t1, -27.0, 7.5, d1, 50.0)), (PUSH_END, end_key(self.cam))]
        C.studio_rig(coll, (0.1, 0, 1.0), 1.15, k=0.5, prefix='EXT_', rot_z=-26.0, rim_k=0.7)
        # interior lights (inside the closed box; they never reach the film)
        self.int_light = C.area_light('EXT_interior', coll, (WIN[0], -0.05, 1.42), (WIN[0], -0.05, 0.85), 0.8, 0.5, 0.0,
                                      (1.0, 0.96, 0.9), spread=120)
        self.int_light2 = C.area_light('EXT_interior_front', coll, (WIN[0], -0.42, 1.40), (WIN[0], 0.0, 0.95), 0.7, 0.05, 0.0,
                                       (1.0, 0.95, 0.88), spread=140)
        self.floor = C.shadow_floor(coll, 0.0, size=40, name='EXT_floor')
        C.contact_shadow(coll, self.floor, (0.05, 0.0, 0.0), height=3.4, spot_w=1300.0, lift_w=10500.0, cone=40, soft=0.7, scale=0.75)

    def _fit_on(self, pts, tgt, az, el, lens, vmax):
        """Smallest distance (largest machine) with every point inside |v| <= vmax and |u| <= 0.45 of the frame
        width (screen fractions as C.screen_xy) for a FIXED target."""
        cam = self.cam
        cam.data.lens = lens
        lo, hi = 0.5, 30.0
        for _ in range(40):
            mid = (lo + hi) / 2
            C.place_camera(cam, tgt, az, el, mid, lens)
            ok = all(abs(C.screen_xy(cam, p)[1]) <= vmax and abs(C.screen_xy(cam, p)[0]) <= 0.45 for p in pts)
            if ok:
                hi = mid
            else:
                lo = mid
        return hi

    # -------------------------------------------------------------- body + window cavity
    def _cabinet(self):
        M, coll = self.M, self.coll
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        for v in bm.verts:
            v.co = Vector((v.co.x * W, v.co.y * D, Z0 + (v.co.z + 0.5) * (Z1 - Z0)))
        body = C._bm_object('cab_body', bm, M['white'], coll)
        body.data.materials.append(M['interior'])
        # cutter: window prism through the front wall + the closed interior box behind it
        cx, wz0, wz1, ww = WIN
        cutters = []
        for k in range(2):
            cb = bmesh.new()
            if k == 0:
                prism_y(cb, rrect(ww, wz1 - wz0, 0.04), YF - 0.05, YF + 0.12, cx, (wz0 + wz1) / 2)
            else:
                bmesh.ops.create_cube(cb, size=1.0, matrix=Matrix.LocRotScale(Vector((cx, YF + 0.03 + 0.425, (wz0 + wz1) / 2 + 0.02)),
                                                                              None, Vector((1.05, 0.85, 0.74))))
            bmesh.ops.recalc_face_normals(cb, faces=cb.faces)
            cme = bpy.data.meshes.new('cab_cut%d' % k)
            cb.to_mesh(cme)
            cb.free()
            cut = bpy.data.objects.new('cab_cut%d' % k, cme)
            coll.objects.link(cut)
            mod = body.modifiers.new('win%d' % k, 'BOOLEAN')
            mod.operation = 'DIFFERENCE'
            mod.solver = 'EXACT'
            mod.object = cut
            cutters.append(cut)
        dg = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(body.evaluated_get(dg))
        for m in list(body.modifiers):
            body.modifiers.remove(m)
        old = body.data
        body.data = new
        bpy.data.meshes.remove(old)
        for cut in cutters:
            me = cut.data
            bpy.data.objects.remove(cut)
            bpy.data.meshes.remove(me)
        for p in new.polygons:
            c = p.center
            inside = abs(c.x - cx) < 0.53 and YF + 0.025 < c.y < YF + 0.9 and wz0 - 0.1 < c.z < wz1 + 0.12
            p.material_index = 1 if inside else 0
            p.use_smooth = True
        new.set_sharp_from_angle(angle=math.radians(35))
        bv = body.modifiers.new('bevel', 'BEVEL')
        bv.width = 0.012
        bv.segments = 3
        bv.limit_method = 'ANGLE'
        bv.angle_limit = math.radians(50)
        self.body = body
        # gasket + glass (recessed 20 mm)
        h = wz1 - wz0
        outer = rrect(ww + 0.024, h + 0.024, 0.052)
        inner = rrect(ww - 0.002, h - 0.002, 0.039)
        frame_y('win_gasket', coll, M['rubber'], outer, inner, YF - 0.004, YF + 0.022, cx, (wz0 + wz1) / 2)
        gb = bmesh.new()
        pts = rrect(ww - 0.004, h - 0.004, 0.038)
        gb.faces.new([gb.verts.new((cx + x, YF + 0.02, (wz0 + wz1) / 2 + z)) for x, z in pts])
        self.glass = C._bm_object('win_glass', gb, M['glass_win'], coll)
        # side panel seams: vertical seam at the rear third, recessed lower rear section (left side)
        for sx in (-1, 1):
            xs = sx * (W / 2 + 0.0006)
            C.box_minmax('side_seam%d' % sx, (xs - 0.001, D / 2 - 0.34, Z0 + 0.03), (xs + 0.001, D / 2 - 0.337, Z1 - 0.03),
                         M['seam'], coll)
        C.box_minmax('side_recess', (-W / 2 - 0.0008, D / 2 - 0.30, Z0 + 0.05), (-W / 2 + 0.0004, D / 2 - 0.03, 0.55),
                     M['white_dk'], coll)
        C.box_minmax('side_recess_seam', (-W / 2 - 0.001, D / 2 - 0.302, 0.55), (-W / 2 + 0.0004, D / 2 - 0.03, 0.553),
                     M['seam'], coll)

    def _front(self):
        M, coll = self.M, self.coll
        y = YF - 0.0006
        hw = W / 2 - 0.004

        def seam_h(z, x0=-hw, x1=hw):
            C.box_minmax('seam_h%.3f' % z, (x0, y - 0.001, z - 0.0015), (x1, y + 0.001, z + 0.0015), M['seam'], coll)
        # kick band (shade white) + seams
        C.box_minmax('kick', (-hw, YF - 0.004, Z0), (hw, YF + 0.02, 0.14), M['white_dk'], coll, bevel=0.004)
        seam_h(0.14)
        seam_h(0.62)
        seam_h(0.73)
        seam_h(0.84, -hw, WIN[0] - WIN[3] / 2 - 0.04)
        seam_h(0.84, WIN[0] + WIN[3] / 2 + 0.04, hw)
        seam_h(1.50, -hw, WIN[0] - WIN[3] / 2 - 0.04)
        seam_h(1.50, WIN[0] + WIN[3] / 2 + 0.04, hw)
        # lower door: vertical centre seam, two recessed pulls
        C.box_minmax('door_seam', (-0.0015, y - 0.001, 0.14), (0.0015, y + 0.001, 0.62), M['seam'], coll)
        for k, x in enumerate((-0.28, 0.28)):
            C.box_minmax('pull%d' % k, (x - 0.04, YF - 0.002, 0.4575), (x + 0.04, YF + 0.004, 0.4825), M['rubber'], coll, bevel=0.003)
        # header: indicators, stop button on a white collar
        zi = 1.68
        for k, x in enumerate((-0.40, -0.33)):
            C.cyl('ind_ring%d' % k, 0.014, 0.008, (x, YF - 0.004, zi), 'Y', M['steel'], coll, verts=24)
            C.cyl('ind%d' % k, 0.010, 0.010, (x, YF - 0.007, zi), 'Y', M['ind'], coll, verts=24)
        C.cyl('ind_ring2', 0.014, 0.008, (0.33, YF - 0.004, zi), 'Y', M['steel'], coll, verts=24)
        C.cyl('ind2', 0.010, 0.010, (0.33, YF - 0.007, zi), 'Y', M['ind'], coll, verts=24)
        C.cyl('ind_ring3', 0.014, 0.008, (0.40, YF - 0.004, zi), 'Y', M['steel'], coll, verts=24)
        C.cyl('ind3', 0.010, 0.010, (0.40, YF - 0.007, zi), 'Y', self.m_ind_g, coll, verts=24)
        C.cyl('stop_collar', 0.032, 0.016, (0.0, YF - 0.008, zi), 'Y', M['white'], coll, verts=40, bevel=0.003)
        C.cyl('stop_stem', 0.011, 0.02, (0.0, YF - 0.025, zi), 'Y', M['red'], coll, verts=24)
        mush = C.lathe('stop_head', [(0.0, 0.0), (0.0165, 0.0), (0.0175, 0.004), (0.016, 0.009), (0.010, 0.013), (0.0, 0.014)],
                       coll, M['red'], seg=40)
        mush.rotation_euler = (math.radians(90), 0, 0)
        mush.location = (0.0, YF - 0.034, zi)

    def _monitors(self):
        M, coll = self.M, self.coll
        px, py = W / 2 + 0.03, YF + 0.03
        C.box_minmax('mon_post', (px - 0.025, py - 0.025, 0.60), (px + 0.025, py + 0.025, 1.72), M['white'], coll, bevel=0.004)
        C.box_minmax('mon_post_cap', (px - 0.027, py - 0.027, 1.72), (px + 0.027, py + 0.027, 1.735), M['white_dk'], coll, bevel=0.003)
        for k, zc in enumerate((1.42, 1.12)):
            mx, my = 0.70, py - 0.025 - 0.035 - 0.03
            C.box_minmax('mon_arm%d' % k, (px - 0.02, my + 0.02, zc - 0.03), (mx + 0.02, py - 0.02, zc + 0.03), M['black_satin'], coll, bevel=0.004)
            C.box_minmax('mon%d' % k, (mx - 0.215, my - 0.0175, zc - 0.135), (mx + 0.215, my + 0.0175, zc + 0.135), M['black_satin'], coll, bevel=0.005)
            C.box_minmax('screen%d' % k, (mx - 0.203, my - 0.0185, zc - 0.123), (mx + 0.203, my - 0.0165, zc + 0.123), self.m_screen, coll)
        # keyboard tray (white sheet metal, 15 mm lip) under the monitors, a plain dark slab on it
        tx, tz = 0.70, 0.96
        C.box_minmax('tray', (tx - 0.20, py - 0.30, tz - 0.01), (tx + 0.20, py - 0.02, tz + 0.01), M['white_dk'], coll, bevel=0.003)
        C.box_minmax('tray_lip', (tx - 0.20, py - 0.30, tz + 0.01), (tx + 0.20, py - 0.29, tz + 0.025), M['white_dk'], coll, bevel=0.002)
        C.box_minmax('tray_arm', (px - 0.02, py - 0.04, tz - 0.03), (tx - 0.1, py - 0.02, tz - 0.01), M['white_dk'], coll, bevel=0.003)
        C.box_minmax('kb_slab', (tx - 0.17, py - 0.24, tz + 0.01), (tx + 0.17, py - 0.10, tz + 0.025), M['black_satin'], coll, bevel=0.004)

    def _lamp(self):
        M, coll = self.M, self.coll
        lx, ly = LAMP
        C.cyl('lamp_base', 0.02, 0.012, (lx, ly, Z1 + 0.006), 'Z', M['white_dk'], coll, verts=24)
        C.cyl('lamp_post', 0.009, 0.12, (lx, ly, Z1 + 0.06), 'Z', M['white'], coll, verts=20)
        C.cyl('lamp_lens', 0.0225, 0.06, (lx, ly, Z1 + 0.15), 'Z', self.m_lamp, coll, verts=40, bevel=0.002)
        C.cyl('lamp_cap', 0.0235, 0.012, (lx, ly, Z1 + 0.186), 'Z', M['white'], coll, verts=40, bevel=0.003)
        C.cyl('lamp_ring', 0.0235, 0.008, (lx, ly, Z1 + 0.116), 'Z', M['white'], coll, verts=40, bevel=0.002)
        bm = bmesh.new()
        bmesh.ops.create_uvsphere(bm, u_segments=32, v_segments=16, radius=1.0)
        self.halo = C._bm_object('lamp_halo', bm, self.m_halo, coll)
        for p in self.halo.data.polygons:
            p.use_smooth = True
        self.halo.location = (lx, ly, Z1 + 0.15)
        self.halo.scale = (0.08, 0.08, 0.08)          # visible radius ~0.03-0.04 m (< 2 lamp diameters)
        self.halo.visible_shadow = False
        self.lamp_light = C.point_light('EXT_lamp_light', coll, (lx, ly - 0.03, Z1 + 0.15), 0.0, (0.2, 1.0, 0.35), radius=0.02)

    def _base(self):
        M, coll = self.M, self.coll
        C.box_minmax('base_frame', (-W / 2 + 0.02, -D / 2 + 0.03, 0.095), (W / 2 - 0.02, D / 2 - 0.03, Z0), M['seam'], coll)
        for i, (x, y) in enumerate(((-0.47, -0.40), (0.47, -0.40), (-0.47, 0.40), (0.47, 0.40))):
            # caster: plate, steel fork, black wheel d 75
            C.box('cst_plate%d' % i, (0.07, 0.07, 0.006), (x, y, 0.092), M['steel'], coll, bevel=0.002)
            C.box('cst_fork%d' % i, (0.045, 0.04, 0.03), (x, y, 0.074), M['steel'], coll, bevel=0.004)
            C.cyl('cst_wheel%d' % i, 0.0375, 0.026, (x, y + 0.01, 0.0375), 'X', M['rubber'], coll, verts=32, bevel=0.004)
            C.cyl('cst_hub%d' % i, 0.012, 0.03, (x, y + 0.01, 0.0375), 'X', M['steel'], coll, verts=20)
            # levelling foot next to it: steel rod + black pad d 50
            fx = x + (0.06 if x < 0 else -0.06)
            C.cyl('foot_rod%d' % i, 0.008, 0.08, (fx, y, 0.055), 'Z', M['steel'], coll, verts=16)
            C.cyl('foot_nut%d' % i, 0.013, 0.012, (fx, y, 0.085), 'Z', M['steel'], coll, verts=6)
            C.cyl('foot_pad%d' % i, 0.025, 0.014, (fx, y, 0.007), 'Z', M['rubber'], coll, verts=32, bevel=0.003)

    def _interior(self):
        M, coll = self.M, self.coll
        cx, wz0, wz1, ww = WIN
        zf = wz0 + 0.01
        C.box_minmax('int_table', (cx - 0.50, YF + 0.05, wz0 - 0.002), (cx + 0.50, YF + 0.85, zf), M['base'], coll, bevel=0.003)
        root = C.new_empty('ext_bench_root', coll)
        loc, sc = bench_root()
        root.scale = (sc, sc, sc)                    # the interior bench fills ~0.85 of the window (示意, REVIEW2 item 3)
        root.location = loc
        self.bench = B.Bench(coll, M, root, base=True, carrier=True, column=True, glints=False, detail=False)
        # a second, generic stage pair at the back right (fills the interior like the photo; 示意)
        r2 = C.new_empty('ext_bench2_root', coll)
        r2.scale = (0.0012, 0.0012, 0.0012)
        r2.location = (cx + 0.30, YF + 0.76, zf + 0.0)
        C.box_minmax('int_col_l', (-160, -20, 0), (-130, 20, 330), M['black'], coll, bevel=2, parent=r2)
        C.box_minmax('int_col_r', (130, -20, 0), (160, 20, 330), M['black'], coll, bevel=2, parent=r2)
        C.box_minmax('int_beam', (-170, -24, 330), (170, 24, 370), M['black'], coll, bevel=2, parent=r2)
        # LED strip along the inside top of the window
        C.box_minmax('int_strip', (cx - 0.47, YF + 0.06, wz1 + 0.025), (cx + 0.47, YF + 0.075, wz1 + 0.035), self.m_strip, coll)
        C.box_minmax('int_strip_back', (cx - 0.48, YF + 0.075, wz1 + 0.02), (cx + 0.48, YF + 0.09, wz1 + 0.04), M['interior'], coll)

    def apply(self, f):
        on_lamp = C.ramp(f, 2, 5)
        on_mon = C.ramp(f, 3, 6)
        on_int = C.ramp(f, 4, 8)
        lp = self.m_lamp.node_tree.nodes['Principled BSDF']
        lp.inputs['Emission Strength'].default_value = 2.4 * on_lamp
        self.m_ind_g.node_tree.nodes['Principled BSDF'].inputs['Emission Strength'].default_value = 6.0 * on_lamp
        C.set_ctrl(self.m_halo, 'CTRL_level', 0.8 * on_lamp)
        self.lamp_light.data.energy = 6.0 * on_lamp
        sp = self.m_screen.node_tree.nodes['Principled BSDF']
        sp.inputs['Emission Strength'].default_value = 0.6 * on_mon
        C.set_ctrl(self.m_strip, 'CTRL_level', on_int)
        self.int_light.data.energy = 9.0 * on_int
        self.int_light2.data.energy = 5.0 * on_int
        # homing move: X carriage 40 mm out and back, Z 20 mm up (f6-15)
        x = 40.0 * C.ramp(f, 6, 10) * (1 - C.ramp(f, 10, 15))
        z = 20.0 * C.ramp(f, 8, 14)
        self.bench.pose(x=x, z=z)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return ExtShot(coll)
