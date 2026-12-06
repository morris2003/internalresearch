"""Shot 'carrier' (S6, frames 112-142, key 126), 1 u = 10 cm.

A square pale-cyan glass carrier (opaque cyan edges + three tapered glint strips) on a mid-grey vacuum
chuck. A rubber roller lays the glossy black TBDB film at room temperature (114.6-119.6, even speed);
right behind the roller the panel reads glossy black, ahead of it bare glass over the grey chuck.
Review 2 #2: no liner (it hid the film and snapped off). Review 3 #6: the roller and feed roll leave by
motion (lift 0.5, +1.0 in X, 119.4-121.6) while trimmed from both ends inward (119.0-121.0); 25 dies
land row by row (serpentine; die k at 121.2 + 0.19 k after a 1.2-frame drop), the pick head following
the latest die. Review 2 #7: a brushed-stainless platen fades in parked 0.45 above the dies
(126.0-128.7), descends 128-130, warm edge strips glow 130.0-131.4 (bond), lifts slowly while it
fades (131.4-134.8); the grey mould compound spreads from the centre over the dies (133.0-136.6, bevel
highlight on its top edge; 133.0-137.4). Camera rises to a 3/4 view (134-138.4).
TBDB structure per TWM676130U / TWI934642B (production film not public); order presumed.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

GS = 3.4
Z_G1 = 0.07
Z_F1 = Z_G1 + 0.015
Z_L1 = Z_F1 + 0.006
DIE = 0.42
DH = 0.07
PITCH = 0.58
LAM_EXIT = (119.4, 121.6)     # review 3 #6: lift 0.5 + travel +1.0 in X
LAM_TRIM = (119.0, 121.0)     # trimmed from the ends inward (|y| 2.1 -> -LAM_BAND): gone before the pick head and
                              # the first dies arrive at 121
LAM_BAND = 0.35
# review 3 #2f: at the 140 dissolve the panel lands where the S7 camera shows the left S7 panel (top-face
# centre at (0.34, 0.37) of the frame, ~0.43 of the width): the S6 end camera drifts there 138.4-141.6
S7_LEFT = (0.34, 0.37, 0.43)


def place_on_screen(sc, cam, pts, az, el, lens, sx, sy, fw, iters=6):
    """Target and distance so `pts` span fw of the width with their centre at screen (sx, sy) (y from the top)."""
    from bpy_extras.object_utils import world_to_camera_view
    tgt, dist = C.fit_frac(sc, cam, pts, (0, 0, 0.1), az, el, lens, fw=fw, fh=0.95)
    tgt = Vector(tgt)
    aspect = sc.render.resolution_y / sc.render.resolution_x
    for _ in range(iters):
        loc, rot = C.orbit(tgt, az, el, dist)
        cam.location, cam.rotation_quaternion = loc, rot
        bpy.context.view_layer.update()
        vs = [world_to_camera_view(sc, cam, Vector(p)) for p in pts]
        cx = sum(v.x for v in vs) / len(vs)
        cy = 1 - sum(v.y for v in vs) / len(vs)
        w = dist * cam.data.sensor_width / lens
        tgt = tgt + (rot @ Vector((1, 0, 0))) * (cx - sx) * w - (rot @ Vector((0, 1, 0))) * (cy - sy) * w * aspect
    return tuple(tgt), dist


def die_order():
    out = []
    for r in range(5):
        cols = range(5) if r % 2 == 0 else range(4, -1, -1)
        for c in cols:
            out.append(((c - 2) * PITCH, (2 - r) * PITCH))
    return out


DIES = die_order()


def t_land(k):
    return 121.2 + 0.19 * k


def die_z(f, k):
    """(z offset above the film, alpha)."""
    t1 = t_land(k)
    t0 = t1 - 1.2
    if f <= t0:
        return 0.3, 0.0
    h = 0.3 * (1 - C.smoothstep((f - t0) / 1.2) ** 1.0)
    # review 1 #1: no alpha fade (stochastic); the die appears under the pick-head nozzle, which sits
    # on it from t0 (same footprint), and rides down with it
    return h, 1.0


class CarrierShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        anod = C.mat_anod('S6 anod')
        ss = C.mat_ss('S6 steel')
        # chuck (chamfered) + glass
        # review 2 #2: mid-grey vacuum chuck, so bare glass reads grey and the laminated film black
        m_chuck = C.pbr('S6 chuck', '#585e67', rough=0.45, metal=0.3, aniso=0.2)
        C.box('S6 chuck', (3.2, 3.2, 0.3), (0, 0, -0.15), m_chuck, coll, bevel=0.04, segs=1)
        self.m_glass = C.mat_glass_illus('S6 glass')
        C.box('S6 glass', (GS, GS, 0.07), (0, 0, 0.035), self.m_glass, coll, bevel=0.004)
        # review 2 #6: tapered glint strips on the glass top (under the film once it is laminated)
        C.mesh_object('S6 glints', C.glint_bm(GS, GS, Z_G1 + 0.0012), coll, C.mat_glint('S6 glint'), smooth=False)
        # review 1 #14: an opaque pale-cyan rim band around the glass top (outside the film), so the
        # full square outline reads on the dark page too
        m_rim = C.pbr('S6 glass rim', '#cdeef2', rough=0.2, coat=0.8, coat_rough=0.05, emit=C.ACCENT_CYAN, emit_strength=0.35)
        RW = 0.05
        for (cx, cy, lx, ly) in ((0, -(GS - RW) / 2, GS, RW), (0, (GS - RW) / 2, GS, RW),
                                 (-(GS - RW) / 2, 0, RW, GS - 2 * RW), ((GS - RW) / 2, 0, RW, GS - 2 * RW)):
            C.box('S6 glass rim', (lx, ly, 0.012), (cx, cy, Z_G1 + 0.006), m_rim, coll)
        # TBDB film (appears behind the roller: CTRL_rx); review 2 #2: no liner
        self.m_film = C.pbr('S6 TBDB film', C.PAL['tbdb'], rough=0.12, coat=0.8, coat_rough=0.03)
        for m in (self.m_film,):
            nt = m.node_tree
            x = C.separate(nt, C.position(nt, 'WORLD'))['X']
            fac = C.maprange(nt, x, C.ctrl(nt, 'CTRL_rx', 9.0), C.mnode(nt, 'SUBTRACT', C.ctrl(nt, 'CTRL_rx', 9.0), 0.02), interp='LINEAR')
            C.fade_holdout(m, fac, ctrl_alpha=True, transparent=True)
        FS = GS - 2 * 0.05
        C.box('S6 film', (FS, FS, 0.015), (0, 0, Z_G1 + 0.0075), self.m_film, coll)
        # laminator: roller, brackets, feed roll and web
        self.lam = C.new_empty('S6 laminator', coll)
        self.m_rub = C.fade_holdout(C.mat_rubber('S6 roller'), None, ctrl_alpha=True)
        self.m_lss = C.fade_holdout(C.mat_ss('S6 lam steel'), None, ctrl_alpha=True)
        self.m_lpw = C.fade_holdout(C.mat_powder('S6 lam bracket'), None, ctrl_alpha=True)
        self.m_feed = C.fade_holdout(C.pbr('S6 feed film', C.PAL['tbdb'], rough=0.12, coat=0.8), None, ctrl_alpha=True)
        # review 3 #6: the laminator leaves by motion (lift 0.5, travel +X past the panel edge) while it is
        # trimmed from both ends inward along its length (spatial holdout on world |y|: it is outermost there,
        # nothing lies behind it); no time fade, so no dark translucent tube at mid exit
        self.lam_mats = [self.m_rub, self.m_lss, self.m_lpw, self.m_feed]
        for m in self.lam_mats:
            nt = m.node_tree
            ay = C.mnode(nt, 'ABSOLUTE', C.separate(nt, C.position(nt, 'WORLD'))['Y'])
            yv = C.ctrl(nt, 'CTRL_yv', 9.0)
            C.fade_holdout(m, C.maprange(nt, ay, C.mnode(nt, 'ADD', yv, LAM_BAND), yv), ctrl_alpha=False)
        self.roller = C.cyl('S6 roller', 0.11, 3.7, (0, 0, 0), self.m_rub, coll, axis='Y', seg=48)
        self.roller.parent = self.lam
        C.cyl('S6 axle', 0.03, 4.1, (0, 0, 0), self.m_lss, coll, axis='Y', seg=16).parent = self.lam
        for sy in (-1, 1):
            C.box('S6 bracket', (0.7, 0.07, 0.5), (0.18, sy * 2.0, 0.18), self.m_lpw, coll, bevel=0.012).parent = self.lam
        self.feed = C.tube_mesh('S6 feed roll', 0.22, 0.05, 3.5, coll, self.m_feed, seg=64, axis='Y')
        self.feed.parent = self.lam
        self.feed.location = (0.36, 0, 0.36)
        C.cyl('S6 feed core', 0.05, 3.9, (0.36, 0, 0.36), self.m_lss, coll, axis='Y', seg=16).parent = self.lam
        pts = C.catmull([Vector((0.36 + 0.12, 0, 0.36 - 0.185)), Vector((0.2, 0, 0.06)), Vector((0.112, 0, 0.0)),
                         Vector((0.06, 0, -0.095)), Vector((0.0, 0, -0.112))], 8)
        bm, _ = C.ribbon_bm(pts, (0, 1, 0), 3.4, 0.006)
        C.mesh_object('S6 feed web', bm, coll, self.m_feed, smooth=False).parent = self.lam
        # dies (per-object alpha via the object colour)
        self.m_die = C.pbr('S6 die', '#3f454f', rough=0.28, metal=0.5, thin_film=(260, 520, 1.6))
        nt = self.m_die.node_tree
        oi = nt.nodes.new('ShaderNodeObjectInfo')
        self.dies = []
        for k, (x, y) in enumerate(DIES):
            ob = C.box('S6 die%02d' % k, (DIE, DIE, DH), (x, y, Z_F1 + DH / 2), self.m_die, coll, bevel=0.004)
            self.dies.append(ob)
        # pick head (block + nozzle + shaft fading upward)
        self.head = C.new_empty('S6 head', coll)
        self.m_hd = C.fade_holdout(C.mat_anod('S6 head'), None, ctrl_alpha=True)
        self.m_hs = C.mat_ss('S6 head shaft')
        fac = C.soft_mask(self.m_hs.node_tree, 'axis', 'OBJECT', axis='Z', d0=0.2, d1=0.55)
        C.fade_holdout(self.m_hs, fac, ctrl_alpha=True)
        C.box('S6 nozzle', (0.42, 0.42, 0.08), (0, 0, 0.04), self.m_hd, coll, bevel=0.01).parent = self.head
        C.box('S6 head block', (0.5, 0.5, 0.35), (0, 0, 0.08 + 0.175), self.m_hd, coll, bevel=0.02).parent = self.head
        sh = C.cyl('S6 head shaft', 0.06, 1.4, (0, 0, 0), self.m_hs, coll, seg=24)
        sh.data.transform(Matrix.Translation((0, 0, 0.7)))
        sh.location = (0, 0, 0.43)
        sh.parent = self.head
        # heated press (review 2 #7): brushed-stainless platen (a light veil at partial alpha, not a dark
        # plate) with a polished face, a thin black insulator band and a short stainless stub on top;
        # warm edge strips; casts no shadows (no dark catcher shadow)
        self.press = C.new_empty('S6 press', coll)
        self.m_pol = C.fade_holdout(C.mat_ss('S6 platen face', rough=0.12), None, ctrl_alpha=True)
        self.m_pb = C.fade_holdout(C.pbr('S6 platen body', '#b4b9bf', rough=0.32, metal=0.6, aniso=0.6), None, ctrl_alpha=True)
        self.m_pins = C.fade_holdout(C.mat_anod('S6 platen insulator'), None, ctrl_alpha=True)
        # a short closed stainless stub (a spatial holdout fade on a closed column shows its cap as a hole)
        self.m_ph = C.fade_holdout(C.mat_ss('S6 press column', rough=0.22), None, ctrl_alpha=True)
        self.m_heat = C.pbr('S6 heat strip', '#6a5446', rough=0.4, emit=C.PAL['heat'], emit_strength=0.0)
        C.fade_holdout(self.m_heat, None, ctrl_alpha=True)
        PS = 3.6
        C.box('S6 platen face', (PS, PS, 0.04), (0, 0, 0.02), self.m_pol, coll).parent = self.press
        # thin black insulator band between the heated face and the stainless body (seen only from the side)
        C.box('S6 platen insulator', (PS - 0.04, PS - 0.04, 0.025), (0, 0, 0.04 + 0.0125), self.m_pins, coll).parent = self.press
        C.box('S6 platen body', (PS, PS, 0.14), (0, 0, 0.065 + 0.07), self.m_pb, coll, bevel=0.02).parent = self.press
        hs = C.cyl('S6 press column', 0.4, 0.22, (0, 0, 0), self.m_ph, coll, seg=48, bevel=0.03)
        hs.data.transform(Matrix.Translation((0, 0, 0.11)))
        hs.location = (0, 0, 0.2)
        hs.parent = self.press
        e = PS / 2 - 0.015
        for (sx, sy, lx, ly) in ((0, -e, PS, 0.03), (0, e, PS, 0.03), (-e, 0, 0.03, PS), (e, 0, 0.03, PS)):
            C.box('S6 heat strip', (lx, ly, 0.03), (sx, sy, 0.015), self.m_heat, coll).parent = self.press
        for ob in self.press.children:
            ob.visible_shadow = False
        # review 2 #2: unlit chuck heat strips are the chuck colour (no heat cue at the room-temperature step)
        self.m_cheat = C.pbr('S6 chuck heat', '#585e67', rough=0.45, metal=0.3, emit=C.PAL['heat'], emit_strength=0.0)
        for (sx, sy, lx, ly) in ((0, -1.6, 3.2, 0.025), (0, 1.6, 3.2, 0.025), (-1.6, 0, 0.025, 3.2), (1.6, 0, 0.025, 3.2)):
            C.box('S6 chuck strip', (lx, ly, 0.025), (sx, sy, -0.0125), self.m_cheat, coll)
        # mould compound (rebuilt per frame)
        # review 1 #7: satin mould top with fine speckle; the chamfered edge catches a soft highlight
        self.m_mould = C.pbr('S6 mould', '#6a6e75', rough=0.4, coat=0.25, coat_rough=0.3, bump=0.12, bump_scale=420.0, bump_dist=0.0015)
        self.mould = C.empty_mesh_object('S6 mould', coll, self.m_mould)
        # review 2 #18: the chamfer ring is a separate, smoother and lighter material: a fine bevel highlight
        self.mould.data.materials.append(C.pbr('S6 mould bevel', '#9a9fa7', rough=0.16, coat=0.6, coat_rough=0.05))
        # lights
        self.rig = C.studio_rig(coll, (0, 0, 0.1), 2.0, k=0.38, prefix='S6_')
        self.heat_light = C.area_light('S6 heat light', coll, (0, 0, 0.17), (0, 0, 0.0), 3.4, 3.4, 0.0, (1.0, 0.55, 0.2), spread=160)
        fl = C.shadow_floor(coll, -0.3, size=40, name='S6_floor')
        C.contact_shadow(coll, fl, (0, 0, 0), height=6.0, spot_w=1550.0, lift_w=7000.0, cone=64, soft=0.9)
        # camera
        self.cam = C.new_camera('S6_Cam', coll, 35)
        pts = C.box_pts(0, 0, 0.0, GS, GS, 0.3)
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, 0, 0.1), -28.0, 35.0, 35.0, fw=0.62, fh=0.8)
        # review 1 #7: the end stays a 3/4 view (el 42, az -15): the mould reads as a slab
        tB, dB = C.fit_frac(sc, self.cam, pts, (0, 0, 0.1), -15.0, 42.0, 35.0, fw=0.6, fh=0.8)
        top = [Vector((x, y, Z_F1 + DH + 0.04)) for x in (-GS / 2, GS / 2) for y in (-GS / 2, GS / 2)]
        tX, dX = place_on_screen(sc, self.cam, top, 0.0, 37.0, 35.0, *S7_LEFT)
        self.K = [(112, (tA, -30.0, 35.0, dA * 1.02, 35.0)), (134.0, (tA, -27.0, 35.0, dA, 35.0)),
                  (138.4, (tB, -15.0, 42.0, dB, 35.0)), (141.6, (tX, 0.0, 37.0, dX, 35.0)), (142, (tX, 0.0, 37.0, dX, 35.0))]

    def apply(self, f):
        # lamination 114.6-119.6 at an even speed (review 2 #2 / #15: smaller per-frame change);
        # roller + feed lift 119.6-121 and fade 119.4-120.8
        rx = C.lerp(-1.75, 1.75, C.trap(f, 114.6, 119.6, acc=0.2))
        film_x = rx if f < 119.8 else 9.0
        if f < 114.9:
            film_x = -9.0
        C.set_ctrl(self.m_film, 'CTRL_rx', film_x)
        la = C.ramp(f, 112.5, 114.5)
        ex = C.trap(f, *LAM_EXIT, acc=0.3)
        lx = rx + 1.0 * ex
        self.lam.location = (lx, 0, Z_L1 + 0.11 + 0.5 * ex)
        self.roller.rotation_euler = (0, lx / 0.11, 0)
        self.feed.rotation_euler = (0, lx / 0.22, 0)
        yv = C.lerp(2.1, -LAM_BAND, C.lin(f, *LAM_TRIM))
        for m in self.lam_mats:
            C.set_ctrl(m, 'CTRL_alpha', la)
            C.set_ctrl(m, 'CTRL_yv', yv)
        hide = la <= 0.001 or f >= LAM_TRIM[1]
        for ob in [self.lam] + list(self.lam.children):
            ob.hide_render = hide
        # dies
        for k, ob in enumerate(self.dies):
            h, a = die_z(f, k)
            x, y = DIES[k]
            ob.location = (x, y, Z_F1 + DH / 2 + h)
            ob.color = (1, 1, 1, a)
            ob.hide_render = a <= 0.001
        # head follows the latest die (smooth path through the serpentine order)
        s = C.clamp01((f - (t_land(0) - 1.2)) / (t_land(24) - t_land(0))) * 24
        i0 = int(min(23, math.floor(s)))
        u = C.smoothstep(s - i0)
        hx = C.lerp(DIES[i0][0], DIES[i0 + 1][0], u)
        hy = C.lerp(DIES[i0][1], DIES[i0 + 1][1], u)
        k_cur = min(24, int(round(s)))
        hz = Z_F1 + DH + die_z(f, k_cur)[0] + 0.002
        hz += 0.15 * C.ramp(f, 126.1, 127.5)      # stays below the parked platen face
        ha = C.ramp(f, 120.2, 121.2) * (1 - C.ramp(f, 126.1, 127.5))
        self.head.location = (hx, hy, hz)
        for m in (self.m_hd, self.m_hs):
            C.set_ctrl(m, 'CTRL_alpha', ha)
        for ob in [self.head] + list(self.head.children):
            ob.hide_render = ha <= 0.001
        # press (review 2 #7): fades in parked 0.45 above the dies (126.0-128.7, linear: three even
        # rendered steps), descends 128-130, bond glow 130.0-131.4, lifts 0.45 slowly while it fades
        # (131.4-134.8 / 131.6-134.8, even steps); nothing of it at key 126
        pz = Z_F1 + DH + 0.03 + 0.45 * (1 - C.ramp(f, 128.0, 130.0)) + 0.45 * C.trap(f, 131.4, 134.8, acc=0.3)
        pa = C.lin(f, 126.0, 128.7) * (1 - C.lin(f, 131.6, 134.8))     # even 3-step fades (dD)
        self.press.location = (0, 0, pz)
        heat = C.ramp(f, 130.0, 130.6) * (1 - C.ramp(f, 131.0, 132.0))
        for m in (self.m_pol, self.m_pb, self.m_pins, self.m_ph, self.m_heat):
            C.set_ctrl(m, 'CTRL_alpha', pa)
        C.set_ctrl(self.m_heat, 'CTRL_emit', 5.0 * heat)
        C.set_ctrl(self.m_cheat, 'CTRL_emit', 5.0 * heat)
        self.heat_light.data.energy = 70.0 * heat
        for ob in [self.press] + list(self.press.children):
            ob.hide_render = pa <= 0.001
        # mould spreads 133.0-137.4 at an even rate (review 2 #15)
        g = C.trap(f, 133.0, 137.4, acc=0.3)
        if g > 0.002:
            a = 1.6 * g          # covers the film up to a thin border (dark border made the 140 halo)
            zt = Z_F1 + DH + 0.04
            ch = min(0.035, 0.5 * a)
            bm = C.prism_bm(C.superellipse_pts(a, a, 8.0, n=96), Z_F1, zt - ch)
            # chamfer ring + top (soft bevel highlight)
            o = C.superellipse_pts(a, a, 8.0, n=96)
            i_ = C.superellipse_pts(a - ch, a - ch, 8.0, n=96)
            lo = [bm.verts.new((x, y, zt - ch)) for (x, y) in o]
            hi = [bm.verts.new((x, y, zt)) for (x, y) in i_]
            n = len(lo)
            for k in range(n):
                fc = bm.faces.new((lo[k], lo[(k + 1) % n], hi[(k + 1) % n], hi[k]))
                fc.material_index = 1
            bm.faces.new(hi)
            C.rebuild(self.mould, bm, smooth=False)
            self.mould.hide_render = False
        else:
            self.mould.hide_render = True
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return CarrierShot(coll)
