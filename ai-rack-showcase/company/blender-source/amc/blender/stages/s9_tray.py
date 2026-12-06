"""Shot 'tray' (S9, frames 194-207, last frame 207), 1 u = 1 cm.

The compute tray of the portal's rack (layout from the portal model CT in ai-rack-showcase/index.html,
+y = rear): steel pan with low walls, dark board, two GPU modules at x +-12.5, y +21.5 carrying the SAME
package as the ft shot plus a ring of dark inductors, a CPU with a silver lid, 8 DDR modules standing on
each side of it, 8 E1.S SSDs and 2 NIC cards at the front, a black front panel with plain vent slots,
stainless screw heads. No logos, labels, stickers, silkscreen, no cold plates.
Review 2 #4 (no soft window across the board): 194-197.5 the REAR part of the tray at full width (both
pan side walls in frame, GPU modules at ~44 % of the width); only the front of the tray fades, along its
own length (Y, 12 u band = 12 % of the length, evaluated on the pan floor). Review 4 #7: 194-196 add only
the two GPU modules near the FT package; the steel pan (195.6-197.6) and then the dark board with its screws
(196.3-198.5) are revealed by a hard-edged rectangle growing from the modules (no time fade, no fade parts). 197.5-205.5 pull back (even speed) to
the whole tray while the window runs to the front a frame behind it (199.0-206.6); 206-207 hold.
"""
import math

import bmesh
import bpy
from mathutils import Matrix, Vector

from lib import common as C
from stages.s9_ft import package, P

BOARD_Y = 9.0
GPU_X, GPU_Y = 12.5, 21.5
CPU_Y = -10.0
Z_B = 1.0                  # board bottom (on standoffs above the pan floor)
BT = 0.16
WY0, BAND = 14.0, 12.0     # review 2 #4: start window (visible y > WY0, fading to 0 at WY0 - BAND)
# review 4 #7: the pan, then the board + screws, revealed by a hard rectangle growing from the GPU modules' footprint
# (half sizes GROW0, x +-18.4 / y 21.5 +-6.5) to the visible tray (GROW1: x +-31, y -7..50); 195 has neither
PAN_GROW = (195.6, 197.6)
BOARD_GROW = (196.3, 198.5)
GROW0, GROW1, GROW_EDGE = (18.6, 6.6), (31.0, 28.6), 0.25


class TrayShot(C.Shot):
    exposure = -0.7

    def __init__(self, coll):
        super().__init__(coll)
        sc = bpy.context.scene
        before = set(bpy.data.materials)
        pan = C.pbr('S9t pan', '#9aa1a8', rough=0.45, metal=0.9, aniso=0.3)
        board = C.pbr('S9t board', '#0e2621', rough=0.78)
        self.m_board = board
        modb = C.pbr('S9t module board', '#173a31', rough=0.6, coat=0.2)
        ind = C.pbr('S9t inductor', '#2e3136', rough=0.6)
        lid = C.mat_steel('S9t cpu lid', tint=C.hexlin('#cfd4d9'), rough=0.25, aniso=0.6)
        dram = C.pbr('S9t dram', '#141518', rough=0.45)
        dimmpcb = C.pbr('S9t dimm pcb', '#1f4a3a', rough=0.5)
        ssd = C.pbr('S9t ssd', '#5f666f', rough=0.5, metal=0.8)
        black = C.pbr('S9t front', '#16171a', rough=0.5)
        ss = C.mat_ss('S9t screw', rough=0.25)
        nicchip = C.pbr('S9t nic chip', '#202226', rough=0.4)
        PY0, PY1 = -49.5, 49.5
        W = 60.0
        # pan floor + 4 low walls
        C.box('S9t pan floor', (W, PY1 - PY0, 0.12), (0, 0, 0.06), pan, coll)
        for (x, y, sx, sy) in ((-W / 2, 0, 0.12, PY1 - PY0), (W / 2, 0, 0.12, PY1 - PY0), (0, PY1, W, 0.12)):
            C.box('S9t pan wall', (sx, sy, 4.0), (x, y, 2.0), pan, coll)
        # board
        C.box('S9t board', (50, 76, BT), (0, BOARD_Y, Z_B + BT / 2), board, coll)
        zt = Z_B + BT
        # GPU modules: module board + package + inductor ring
        pm = {}
        for sx in (-1, 1):
            cx = sx * GPU_X
            C.box('S9t gpu board', (11.8, 11.8, 0.18), (cx, GPU_Y, zt + 0.09), modb, coll)
            par = C.new_empty('S9t gpu pkg', coll)
            par.location = (cx, GPU_Y, zt + 0.18 + 0.2)
            _, pm = package(coll, 'S9t pkg', parent=par, mats=pm, balls=False)
            bm = bmesh.new()
            for k in range(28):
                a = 2 * math.pi * (k + 0.5) / 28
                r = 4.9
                x, y = r * math.cos(a), r * math.sin(a)
                x = max(-5.3, min(5.3, x * 1.15))
                y = max(-5.3, min(5.3, y * 1.15))
                g = bmesh.ops.create_cube(bm, size=1.0)['verts']
                for v in g:
                    v.co = Vector((v.co.x * 0.7 + cx + x, v.co.y * 0.7 + GPU_Y + y, v.co.z * 0.45 + zt + 0.18 + 0.225))
            C.mesh_object('S9t inductors', bm, coll, ind, smooth=False)
        # CPU with a silver lid
        C.box('S9t cpu sub', (7.6, 7.6, 0.3), (0, CPU_Y, zt + 0.15), C.pbr('S9t cpu sub', '#1b3a32', rough=0.5), coll)
        C.box('S9t cpu lid', (7.0, 7.0, 0.5), (0, CPU_Y, zt + 0.3 + 0.25), lid, coll, bevel=0.15)
        # DDR modules: 8 per side, standing, long axis X
        for sx in (-1, 1):
            for k in range(8):
                y = CPU_Y + (3.5 - k) * 1.1
                cx = sx * 12.27
                C.box('S9t dimm', (13.3, 0.12, 3.1), (cx, y, zt + 1.55 + 0.25), dimmpcb, coll)
                bm = bmesh.new()
                for d in (1.6, 2.72, 3.84, 4.96, 6.08):
                    for s2 in (-1, 1):
                        for face in (-1, 1):
                            g = bmesh.ops.create_cube(bm, size=1.0)['verts']
                            for v in g:
                                v.co = Vector((v.co.x * 0.9 + cx + s2 * d, v.co.y * 0.1 + y + face * 0.11, v.co.z * 1.1 + zt + 1.5))
                C.mesh_object('S9t dram', bm, coll, dram, smooth=False)
                C.box('S9t dimm slot', (14.0, 0.5, 0.5), (cx, y, zt + 0.25), black, coll)
        # E1.S SSDs across the front, NIC cards
        for sx in (-1, 1):
            for k in range(4):
                x = sx * (9.4 + 4.4 * k)
                C.box('S9t ssd', (3.35, 10.8, 1.0), (x, -42.6, 0.12 + 0.5 + 0.4), ssd, coll, bevel=0.08)
            C.box('S9t nic', (4.0, 6.0, 0.16), (sx * 2.45 * 1.6, -40.5, 0.12 + 1.2), dimmpcb, coll)
            C.box('S9t nic chip', (1.6, 1.6, 0.25), (sx * 2.45 * 1.6, -40.0, 0.12 + 1.4), nicchip, coll)
        # front panel with plain vent slots
        fp = C.pbr('S9t front panel', '#16171a', rough=0.5)
        nt = fp.node_tree
        p = C.principled(nt)
        sep = C.separate(nt, C.position(nt, 'OBJECT'))
        fr = C.mnode(nt, 'FRACT', C.mnode(nt, 'DIVIDE', sep['X'], 1.2))
        slot = C.mask_mul(nt, C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', fr, 0.5)), 0.2, 0.15, interp='LINEAR'),
                          C.maprange(nt, C.mnode(nt, 'ABSOLUTE', sep['Z']), 1.2, 1.1, interp='LINEAR'),
                          C.maprange(nt, C.mnode(nt, 'ABSOLUTE', sep['X']), 26.0, 25.8, interp='LINEAR'))
        mx = nt.nodes.new('ShaderNodeMix')
        mx.data_type = 'RGBA'
        nt.links.new(slot, mx.inputs['Factor'])
        mx.inputs['A'].default_value = (*C.hexlin('#2a2c31'), 1)
        mx.inputs['B'].default_value = (*C.hexlin('#101114'), 1)     # vents: low contrast (no floating dashes)
        nt.links.new(mx.outputs['Result'], p.inputs['Base Color'])
        C.box('S9t front panel', (W + 0.4, 1.2, 4.3), (0, PY0 - 0.6, 2.15), fp, coll, bevel=0.05)
        # screws
        holes = [(-23.5, 45.5), (23.5, 45.5), (-23.5, 20), (23.5, 20), (-23.5, -5), (23.5, -5), (-23.5, -27.5), (23.5, -27.5), (0, 34.5), (0, -27.5)]
        for (x, z) in holes:
            C.cyl('S9t screw', 0.45, 0.2, (x, -z + 0.0 + 0 * BOARD_Y, zt + 0.1), ss, coll, seg=20, bevel=0.05)
        # review 4 #7: 194-196 add only the two GPU modules near the FT package (the pan read as a grey translucent
        # plate behind the FT socket at 195). The pan (floor + walls) and then the board with its screws are revealed
        # by a hard-edged rectangle in tray coordinates growing from the GPU modules (no time fade: a 196-198.5 fade
        # left the pan and board as translucent sheets at 197, ghost 0.17)
        self.pan_mats = [pan]
        self.board_mats = [board, ss]
        # window along the tray's own length: every material fades toward the front (y < CTRL_wy) over
        # 9 u (HOLDOUT), so the close start on the GPU modules never reaches the frame edge; the window
        # opens fully during the pull-back
        # review 1 #9: the world-Y window is evaluated where the camera ray meets the pan floor (P continued
        # along the view direction down to z 0.12), so every surface on a pixel gets the same factor: a
        # hidden front part can no longer cut a hole or leave an outline in what lies behind it
        self.mats = [m for m in bpy.data.materials if m not in before]
        for m in self.mats:
            self.screen_window(m)
        for m in self.pan_mats:
            self.grow_window(m, holdout=True)       # nothing but the (dark) catcher lies behind the pan
        for m in self.board_mats:
            self.grow_window(m, holdout=False)      # Transparent: the pan shows where the board is not yet
        # lights + contact shadow (the shadow spot comes on only once the window has opened)
        self.rig = C.studio_rig(coll, (0, 0, 2.0), 40.0, k=0.36, prefix='S9t_')
        fl = C.shadow_floor(coll, 0.0, size=400, name='S9t_floor')
        self.spot, _ = C.contact_shadow(coll, fl, (0, 0, 0), height=120.0, spot_w=6.6e5, lift_w=2.6e6, cone=70, soft=20.0)
        # review 1 #9: the shadow catcher gets the same reveal window (the hidden front of the pan still
        # cast a hard shadow outline that ran to the frame bottom)
        fm = fl.data.materials[0]
        self.screen_window(fm)
        self.mats.append(fm)
        # camera
        self.cam = C.new_camera('S9t_Cam', coll, 50)
        # review 2 #4: the rear part of the tray (y > WY0 - BAND) at full width
        y0 = WY0 - BAND
        ptsA = C.box_pts(0, (y0 + PY1) / 2, 2.0, W + 0.4, PY1 - y0, 4.0)
        tA, dA = C.fit_frac(sc, self.cam, ptsA, (0, GPU_Y, zt), 22.0, 40.0, 50.0, fw=0.72, fh=0.8)
        ptsB = C.box_pts(0, 0, 2.0, W, PY1 - PY0 + 1.2, 4.3)
        tB, dB = C.fit_frac(sc, self.cam, ptsB, (0, 0, 1.0), 26.0, 42.0, 50.0, fw=0.82, fh=0.76)
        self.K = [(194, (tA, 21.0, 40.0, dA, 50.0)), (197.5, (tA, 22.0, 40.0, dA * 0.99, 50.0)),
                  (205.5, (tB, 26.0, 42.0, dB, 50.0)), (207, (tB, 26.2, 42.0, dB * 0.998, 50.0))]

    @staticmethod
    def screen_window(m):
        nt = m.node_tree
        g = nt.nodes.new('ShaderNodeNewGeometry')
        P = C.separate(nt, g.outputs['Position'])
        I = C.separate(nt, g.outputs['Incoming'])
        sdist = C.mnode(nt, 'DIVIDE', C.mnode(nt, 'SUBTRACT', P['Z'], 0.12), C.mnode(nt, 'MAXIMUM', I['Z'], 0.05))
        qy = C.mnode(nt, 'SUBTRACT', P['Y'], C.mnode(nt, 'MULTIPLY', I['Y'], sdist))
        qx = C.mnode(nt, 'SUBTRACT', P['X'], C.mnode(nt, 'MULTIPLY', I['X'], sdist))
        wy = C.ctrl(nt, 'CTRL_wy', -99.0)
        fy = C.maprange(nt, qy, C.mnode(nt, 'SUBTRACT', wy, BAND), wy)
        # review 2 #4: no X window any more (the soft rounded patch read as a vignette)
        C.fade_holdout(m, fy, ctrl_alpha=False)

    @staticmethod
    def floor_q(nt):
        """(qx, qy): where the camera ray through this point meets the pan floor (z 0.12)."""
        g = nt.nodes.new('ShaderNodeNewGeometry')
        P = C.separate(nt, g.outputs['Position'])
        I = C.separate(nt, g.outputs['Incoming'])
        sdist = C.mnode(nt, 'DIVIDE', C.mnode(nt, 'SUBTRACT', P['Z'], 0.12), C.mnode(nt, 'MAXIMUM', I['Z'], 0.05))
        return (C.mnode(nt, 'SUBTRACT', P['X'], C.mnode(nt, 'MULTIPLY', I['X'], sdist)),
                C.mnode(nt, 'SUBTRACT', P['Y'], C.mnode(nt, 'MULTIPLY', I['Y'], sdist)))

    @classmethod
    def grow_window(cls, m, holdout):
        """Review 4 #7: hard-edged rectangle (half sizes CTRL_gx, CTRL_gy) about the GPU modules' centre, evaluated
        on the pan floor like screen_window (every surface on a pixel gets the same factor)."""
        nt = m.node_tree
        qx, qy = cls.floor_q(nt)
        gx, gy = C.ctrl(nt, 'CTRL_gx', 999.0), C.ctrl(nt, 'CTRL_gy', 999.0)
        fx = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', qx), C.mnode(nt, 'ADD', gx, GROW_EDGE), gx, interp='LINEAR')
        fy = C.maprange(nt, C.mnode(nt, 'ABSOLUTE', C.mnode(nt, 'SUBTRACT', qy, GPU_Y)), C.mnode(nt, 'ADD', gy, GROW_EDGE), gy, interp='LINEAR')
        C.fade_holdout(m, C.mnode(nt, 'MULTIPLY', fx, fy), ctrl_alpha=False, transparent=not holdout)

    def apply(self, f):
        C.cam_keys_apply(self.cam, f, self.K, ease=lambda x, a, b: C.trap(x, a, b, acc=0.3))
        wy = C.lerp(WY0, -62.0, C.trap(f, 199.0, 206.6, acc=0.3))     # trails the pull-back: nothing at the frame edge
        for m in self.mats:
            C.set_ctrls(m, CTRL_wy=wy)
        for mats, win in ((self.pan_mats, PAN_GROW), (self.board_mats, BOARD_GROW)):
            u = C.lin(f, *win)
            gx, gy = (C.lerp(GROW0[0], GROW1[0], u), C.lerp(GROW0[1], GROW1[1], u)) if u < 1.0 else (999.0, 999.0)
            for m in mats:
                C.set_ctrls(m, CTRL_gx=gx, CTRL_gy=gy)
        self.spot.data.energy = 6.6e5 * C.ramp(f, 199, 204)


def build(coll, **kw):
    return TrayShot(coll)
