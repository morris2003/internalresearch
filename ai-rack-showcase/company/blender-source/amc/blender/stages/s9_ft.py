"""Shot 'ft' (S9, frames 182-198, key 190), 1 u = 1 cm (package width P = 7).

A GPU-like package (no lid, no marking: substrate, centre die, 4 HBM stacks, passives, 14 x 14 BGA) sits
in a black test socket with 12 x 12 gold-crowned pogo pins; a green load board under it fades out
radially; a black IC tray (left) and a black clean-pad tray (right, lavender striped pads, one pocket
empty) fade toward the frame edges. The handler lifts the package out (184-186.5, the pin tips are now
dark grey), comes back from the right with a lavender clean pad (187-189), lowers (189-190), presses
(190-191: the pad sinks 0.05, the pins compress) and leaves to the right (191-193); the tips are bright
gold again. Refs: deck p.9 FT drawing, TWM598403U fig 3C / 3F, deck p.8 pad photo.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C

P = 7.0
SOCK = 1.8 * P
POCK = P + 0.2
Z_FLOOR = -0.4
PIN_H = 0.15
Z_PIN = Z_FLOOR + PIN_H
BALL_R = 0.17
Z_SUB0 = Z_PIN + 2 * BALL_R - 0.02         # substrate bottom when seated
SUB_T = 0.25


def package(coll, prefix, parent=None, mats=None, balls=True):
    """The GPU-like package (shared with the tray shot). Local origin: substrate bottom centre."""
    M = mats or {}
    if not M:
        M['sub'] = C.pbr(prefix + ' substrate', '#18322b', rough=0.5, coat=0.25)
        M['die'] = C.pbr(prefix + ' die', '#2a2f3a', rough=0.16, metal=0.7, thin_film=(260, 600, 0.6))
        M['hbm'] = mat_hbm(prefix + ' hbm')
        M['cap'] = C.pbr(prefix + ' passive', '#b8935e', rough=0.5)
        M['ball'] = C.pbr(prefix + ' ball', '#c5cbd2', rough=0.25, metal=1.0)
    obs = []
    obs.append(C.box(prefix + ' substrate', (P, P, SUB_T), (0, 0, SUB_T / 2), M['sub'], coll, bevel=0.02))
    obs.append(C.box(prefix + ' die', (2.4, 3.0, 0.12), (0, 0, SUB_T + 0.06), M['die'], coll, bevel=0.01))
    for sx in (-1, 1):
        for sy in (-1, 1):
            obs.append(C.box(prefix + ' hbm', (0.8, 1.1, 0.14), (sx * 1.85, sy * 0.75, SUB_T + 0.07), M['hbm'], coll, bevel=0.01))
    bm = bmesh.new()
    for k in range(24):
        a = 2 * math.pi * k / 24
        r = 2.95 + 0.1 * (k % 2)
        x, y = r * math.cos(a), r * math.sin(a)
        if abs(x) > 3.2 or abs(y) > 3.2:
            continue
        g = bmesh.ops.create_cube(bm, size=1.0)['verts']
        for v in g:
            v.co = Vector((v.co.x * 0.22 + x, v.co.y * 0.12 + y, v.co.z * 0.1 + SUB_T + 0.05))
    obs.append(C.mesh_object(prefix + ' passives', bm, coll, M['cap'], smooth=False))
    if balls:
        proto = C.proto_sphere(prefix + ' ball proto', coll, None, subdiv=2)
        pc = C.point_cloud(prefix + ' bga', coll, proto, M['ball'])
        pts = [((i - 6.5) * 0.45, (j - 6.5) * 0.45, -BALL_R + 0.03) for i in range(14) for j in range(14)]
        C.set_points(pc, pts, [BALL_R] * len(pts))
        obs.append(pc)
    if parent is not None:
        for ob in obs:
            ob.parent = parent
    return obs, M


def mat_hbm(name):
    """Dark grey stack with fine horizontal layer lines."""
    mat = C.pbr(name, '#3a3d43', rough=0.4, metal=0.3)
    nt = mat.node_tree
    p = C.principled(nt)
    z = C.separate(nt, C.position(nt, 'OBJECT'))['Z']
    fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', z, 0.02))
    line = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), 0.38, 0.5, interp='LINEAR')
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    nt.links.new(line, mx.inputs['Factor'])
    mx.inputs['A'].default_value = (*C.hexlin('#3a3d43'), 1)
    mx.inputs['B'].default_value = (*C.hexlin('#1d1f23'), 1)
    nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
    return mat


def mat_pad(name):
    mat = C.pbr(name, C.PAL['pad'], rough=0.62, sheen=0.05, spec=0.3)
    nt = mat.node_tree
    p = C.principled(nt)
    sep = C.separate(nt, C.position(nt, 'OBJECT'))
    fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', sep['Y'], 0.42))
    st = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), 0.3, 0.38, interp='LINEAR')
    mx = nt.nodes.new('ShaderNodeMix')
    mx.data_type = 'RGBA'
    nt.links.new(st, mx.inputs['Factor'])
    mx.inputs['A'].default_value = (*C.hexlin('#b98cb8'), 1)      # pad lavender (darkened: AgX bleaches pastels)
    mx.inputs['B'].default_value = (*C.hexlin('#d3b0d2'), 1)
    # faint grey dot grid on the underside after the press (CTRL_dots)
    fx = C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', C.mnode(nt, 'ADD', sep['X'], 0.25), 0.5)), 0.5)
    fy = C.mnode(nt, 'SUBTRACT', C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', C.mnode(nt, 'ADD', sep['Y'], 0.25), 0.5)), 0.5)
    dd = C.mnode(nt, 'SQRT', C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', fx, fx), C.mnode(nt, 'MULTIPLY', fy, fy)))
    dot = C.mnode(nt, 'MULTIPLY', C.maprange(nt, dd, 0.2, 0.12, interp='SMOOTHSTEP'), C.maprange(nt, sep['Z'], 0.05, 0.0, interp='LINEAR'))
    dot = C.mnode(nt, 'MULTIPLY', dot, C.ctrl(nt, 'CTRL_dots', 0.0))
    m2 = nt.nodes.new('ShaderNodeMix')
    m2.data_type = 'RGBA'
    nt.links.new(dot, m2.inputs['Factor'])
    nt.links.new(mx.outputs['Result'], m2.inputs['A'])
    m2.inputs['B'].default_value = (*C.hexlin('#6c6670'), 1)
    nt.links.new(m2.outputs['Result'], p.inputs['Base Color'])
    return mat


class FtShot(C.Shot):
    exposure = -0.6

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        blk = C.pbr('S9 socket black', '#141517', rough=0.45)
        ss = C.mat_steel('S9 steel', tint=C.hexlin('#a7acb1'), rough=0.34, aniso=0.5)
        # load board, fading radially past 8 u
        pcb = C.pbr('S9 load board', C.PAL['pcb'], rough=0.45, coat=0.3)
        C.fade_holdout(pcb, C.soft_mask(pcb.node_tree, 'axis', 'WORLD', axis='X', d0=8.2, d1=10.2, absolute=True), ctrl_alpha=False)
        C.box('S9 load board', (24, 15.0, 0.24), (0, 0, -1.6 - 0.12), pcb, coll, bevel=0.04)
        # socket body with a chamfered pocket
        h = SOCK / 2
        q = POCK / 2
        C.box('S9 socket base', (SOCK, SOCK, 1.2), (0, 0, -1.6 + 0.6), blk, coll, bevel=0.05)
        w = h - q
        for (x, y, sx, sy) in ((0, q + w / 2, SOCK, w), (0, -q - w / 2, SOCK, w), (q + w / 2, 0, w, POCK), (-q - w / 2, 0, w, POCK)):
            C.box('S9 socket wall', (sx, sy, 0.4), (x, y, -0.2), blk, coll, bevel=0.05)
        # stainless frame plate with 4 screws
        bm = bmesh.new()
        outer = [(-5.6, -5.6), (5.6, -5.6), (5.6, 5.6), (-5.6, 5.6)]
        inner = [(-4.2, -4.2), (4.2, -4.2), (4.2, 4.2), (-4.2, 4.2)]
        vo_t = [bm.verts.new((x, y, 0.1)) for x, y in outer]
        vi_t = [bm.verts.new((x, y, 0.1)) for x, y in inner]
        vo_b = [bm.verts.new((x, y, 0.0)) for x, y in outer]
        vi_b = [bm.verts.new((x, y, 0.0)) for x, y in inner]
        for k in range(4):
            j = (k + 1) % 4
            bm.faces.new((vi_t[k], vo_t[k], vo_t[j], vi_t[j]))
            bm.faces.new((vi_b[j], vo_b[j], vo_b[k], vi_b[k]))
            bm.faces.new((vo_t[k], vo_b[k], vo_b[j], vo_t[j]))
            bm.faces.new((vi_t[j], vi_b[j], vi_b[k], vi_t[k]))
        C.mesh_object('S9 frame plate', bm, coll, ss, smooth=False)
        for sx in (-1, 1):
            for sy in (-1, 1):
                C.cyl('S9 screw', 0.35, 0.18, (sx * 4.9, sy * 4.9, 0.19), ss, coll, seg=24, bevel=0.03)
        # pogo pins: barrels + gold crowns (CTRL_dirt darkens the tips)
        self.m_barrel = C.mat_ss('S9 pin barrel', rough=0.3)
        self.m_crown = C.pbr('S9 pin crown', C.PAL['gold'], rough=0.2, metal=1.0)
        nt = self.m_crown.node_tree
        p = C.principled(nt)
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(C.ctrl(nt, 'CTRL_dirt', 0.0), mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin(C.PAL['gold']), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#4a4846'), 1)
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
        nt.links.new(C.mnode(nt, 'ADD', 0.2, C.mnode(nt, 'MULTIPLY', C.ctrl(nt, 'CTRL_dirt', 0.0), 0.4)), p.inputs['Roughness'])
        self.pins = C.new_empty('S9 pins', coll)
        bmb, bmc = bmesh.new(), bmesh.new()
        for i in range(12):
            for j in range(12):
                x, y = (i - 5.5) * 0.5, (j - 5.5) * 0.5
                g = bmesh.ops.create_cone(bmb, cap_ends=True, segments=10, radius1=0.06, radius2=0.06, depth=PIN_H)
                for v in g['verts']:
                    v.co += Vector((x, y, Z_FLOOR + PIN_H / 2 - 0.03))
                g = bmesh.ops.create_cone(bmc, cap_ends=True, segments=10, radius1=0.09, radius2=0.03, depth=0.06)
                for v in g['verts']:
                    v.co += Vector((x, y, Z_PIN - 0.03))
        C.mesh_object('S9 pin barrels', bmb, coll, self.m_barrel, smooth=True, sharp_angle=40).parent = self.pins
        C.mesh_object('S9 pin crowns', bmc, coll, self.m_crown, smooth=True, sharp_angle=40).parent = self.pins
        # trays: IC (left, holds packages) and clean-pad (right, lavender pads, one pocket empty)
        self.m_tray = {}
        for side, nm in ((-1, 'IC'), (1, 'pad')):
            m = C.pbr('S9 tray ' + nm, '#16171a', rough=0.5)
            nt = m.node_tree
            x = C.separate(nt, C.position(nt, 'WORLD'))['X']
            # review 1 #17: CTRL_tw slides the fade inward (193-197), so the black trays wipe out along X
            # during the ft -> tray dissolve instead of making grey boxes at 50 %
            fac = C.maprange(nt, C.mnode(nt, 'ADD', C.mnode(nt, 'MULTIPLY', x, float(side)), C.ctrl(nt, 'CTRL_tw', 0.0)), 14.3, 12.2)
            C.fade_holdout(m, fac, ctrl_alpha=False)
            self.m_tray[nm] = m
            x0 = side * (h + 1.4)
            self.tray_bm(coll, 'S9 tray ' + nm, m, x0, side)
        self.tw_mats = self.tw_mats if hasattr(self, 'tw_mats') else []
        self.m_pad = mat_pad('S9 pad')
        self.m_padtray = mat_pad('S9 pad in tray')
        nt = self.m_padtray.node_tree
        x = C.separate(nt, C.position(nt, 'WORLD'))['X']
        C.fade_holdout(self.m_padtray, C.maprange(nt, C.mnode(nt, 'ADD', x, C.ctrl(nt, 'CTRL_tw', 0.0)), 14.3, 12.2), ctrl_alpha=False)
        pmats = {}
        for nm, col, kw in (('sub', '#18322b', dict(rough=0.5, coat=0.25)), ('die', '#2a2f3a', dict(rough=0.16, metal=0.7)),
                            ('hbm', '#3a3d43', dict(rough=0.4, metal=0.3)), ('cap', '#b8935e', dict(rough=0.5)), ('ball', '#c5cbd2', dict(rough=0.25, metal=1.0))):
            m = C.pbr('S9 trayIC ' + nm, col, **kw)
            nt = m.node_tree
            xx = C.separate(nt, C.position(nt, 'WORLD'))['X']
            C.fade_holdout(m, C.maprange(nt, C.mnode(nt, 'SUBTRACT', xx, C.ctrl(nt, 'CTRL_tw', 0.0)), -14.3, -12.2), ctrl_alpha=False)
            pmats[nm] = m
        self.tw_mats = list(pmats.values())
        for (cx, cy) in self.pockets(-1):
            par = C.new_empty('S9 tray pkg', coll)
            par.location = (cx, cy, -1.0 + 0.25)
            package(coll, 'S9 tray pkg', parent=par, mats=pmats, balls=False)
        for k, (cx, cy) in enumerate(self.pockets(1)):
            if k == 0:
                continue                      # the empty pocket: its pad is on the handler
            C.box('S9 tray pad', (P, P, 0.3), (cx, cy, -1.0 + 0.25 + 0.15), self.m_padtray, coll, bevel=0.03)
        # package on the handler, handler head (pad, nozzle block, shaft fading upward)
        self.pkg = C.new_empty('S9 package', coll)
        self.m_pkg = {}
        package(coll, 'S9 pkg', parent=self.pkg, mats=self.m_pkg)
        for m in self.m_pkg.values():
            C.fade_holdout(m, None, ctrl_alpha=True)
        self.pad = C.box('S9 clean pad', (P, P, 0.3), (0, 0, 0), self.m_pad, coll, bevel=0.03)
        C.fade_holdout(self.m_pad, None, ctrl_alpha=True)
        self.head = C.new_empty('S9 head', coll)
        self.m_hblk = C.fade_holdout(C.mat_anod('S9 head block'), None, ctrl_alpha=True)
        self.m_hrub = C.fade_holdout(C.mat_rubber('S9 head pad'), None, ctrl_alpha=True)
        self.m_hss = C.mat_ss('S9 head shaft')
        C.fade_holdout(self.m_hss, C.soft_mask(self.m_hss.node_tree, 'axis', 'OBJECT', axis='Z', d0=2.0, d1=4.5), ctrl_alpha=True)
        C.box('S9 suction pad', (3.6, 3.6, 0.15), (0, 0, 0.075), self.m_hrub, coll, bevel=0.04).parent = self.head
        C.box('S9 nozzle block', (0.7 * P, 0.7 * P, 1.2), (0, 0, 0.15 + 0.6), self.m_hblk, coll, bevel=0.08).parent = self.head
        sh = C.cyl('S9 head shaft', 0.6, 7.0, (0, 0, 0), self.m_hss, coll, seg=32)
        sh.data.transform(Matrix.Translation((0, 0, 3.5)))
        sh.location = (0, 0, 1.35)
        sh.parent = self.head
        # lights (no floor: the load board fades)
        self.rig = C.studio_rig(coll, (0, 0, 0), 10.0, k=0.36, prefix='S9_')
        self.cam = C.new_camera('S9_Cam', coll, 85)
        pts = C.box_pts(0, 0, -0.8, SOCK, SOCK, 1.6)
        tA, dA = C.fit_frac(sc, self.cam, pts, (0, 0, 0), 20.0, 32.0, 85.0, fw=0.38, fh=0.9, recenter=False)
        self.K = [(182, ((0, 0, 0.3), 19.0, 32.0, dA, 85.0)), (198, ((0, 0, 0.0), 21.0, 32.5, dA * 0.97, 85.0))]

    def pockets(self, side):
        h = SOCK / 2
        x0 = side * (h + 1.4)
        out = []
        for i in range(3):
            for j in range(2):
                out.append((x0 + side * (0.6 + 4.1 + 8.4 * i), (j - 0.5) * 8.4))
        return out

    def tray_bm(self, coll, name, mat, x0, side):
        """Black tray: base plate + raised grid walls around 3 x 2 pockets (fades toward the edge)."""
        L = 0.6 + 8.4 * 3 + 0.6
        W = 8.4 * 2 + 1.2
        xc = x0 + side * L / 2
        C.box(name + ' base', (L, W, 0.25), (xc, 0, -1.0 + 0.125), mat, coll, bevel=0.05)
        for j in range(3):
            y = (j - 1) * 8.4
            C.box(name + ' rib', (L, 0.6, 0.55), (xc, y, -1.0 + 0.25 + 0.27), mat, coll, bevel=0.06)
        for i in range(4):
            x = x0 + side * (0.3 + 8.4 * i + (0.3 if i == 0 else 0))
            C.box(name + ' rib', (0.6, W, 0.55), (x, 0, -1.0 + 0.25 + 0.27), mat, coll, bevel=0.06)

    def apply(self, f):
        seat = Z_SUB0
        # package: in the socket until 184, then lifted up-left and faded (184-186.5)
        up = C.ramp(f, 184, 186.5)
        pkx = -9.0 * C.ramp(f, 184.8, 186.5)
        pkz = seat + 5.0 * up
        pa = 1 - C.ramp(f, 185.4, 186.5)
        self.pkg.location = (pkx, 0, pkz)
        for m in self.m_pkg.values():
            C.set_ctrl(m, 'CTRL_alpha', pa)
        for ob in [self.pkg] + list(self.pkg.children):
            ob.hide_render = pa <= 0.001
        # pad: enters from the right 187-189, lowers 189-190, presses 190-191, leaves 191-193
        press = C.ramp(f, 190, 190.6) * (1 - C.ramp(f, 190.6, 191.2))
        if f < 189:
            px = 13.0 * (1 - C.ramp(f, 187, 189))
            pz = Z_PIN + 3.0
        elif f < 191:
            px = 0.0
            pz = Z_PIN + 3.0 * (1 - C.ramp(f, 189, 190)) - 0.05 * press
        else:
            px = 13.0 * C.ramp(f, 191.5, 193)
            pz = Z_PIN + 3.0 * C.ramp(f, 191, 192)
        pda = C.ramp(f, 186.8, 187.8) * (1 - C.ramp(f, 192.2, 193))
        self.pad.location = (px, 0, pz + 0.15)
        C.set_ctrl(self.m_pad, 'CTRL_alpha', pda)
        C.set_ctrl(self.m_pad, 'CTRL_dots', 0.8 * C.ramp(f, 190.5, 191))
        self.pad.hide_render = pda <= 0.001
        # pins compress under the press, tips dark until the pad cleans them
        self.pins.location = (0, 0, -0.05 * press)
        C.set_ctrl(self.m_crown, 'CTRL_dirt', 1.0 - C.ramp(f, 190.5, 191.0))
        # head: on the package (182-186.5), on the pad (187-193)
        if f < 186.6:
            hx, hz, ha = pkx, pkz + SUB_T + 0.2, pa
        else:
            hx, hz, ha = px, pz + 0.3, pda
        self.head.location = (hx, 0, hz)
        for m in (self.m_hblk, self.m_hrub, self.m_hss):
            C.set_ctrl(m, 'CTRL_alpha', ha)
        for ob in [self.head] + list(self.head.children):
            ob.hide_render = ha <= 0.001
        tw = 12.5 * C.ramp(f, 193.0, 197.0)
        for m in list(self.m_tray.values()) + [self.m_padtray] + self.tw_mats:
            C.set_ctrl(m, 'CTRL_tw', tw)
        C.cam_keys_apply(self.cam, f, self.K)


def build(coll, **kw):
    return FtShot(coll)
