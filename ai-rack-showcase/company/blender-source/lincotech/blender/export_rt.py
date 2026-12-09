"""Real-time (WebGL) export of the Lincotech (凌嘉科) CORONA hero scene: geometry + baked tracks for company/lincotech/rt/.

    python export_rt.py [--out ../../../lincotech/rt] [--only via,hero] [--step 0.25]

Uses the shared exporter blender-source/tools/rt_export.py through rt_scene.py (an adapter that presents this scene's
views + DISSOLVES as shots; see its docstring). The scene code is not changed: every shot is built and posed by
scene.build() / scene.apply_frame(f, view) exactly as render_seq.py does.
Scene-specific choices:
- shots = views in timeline order: ext 0-54, cut 46-69, clean 64-78, cut2 73-112, hero 104-141, board 133-165,
  ext2 156-189, via 180-219 (each spans its dissolves; company/lincotech/rt/scene.js blends them with the scene's own
  weights: cross = smootherstep, dip = a out before b in);
- step 0.25 frame (tracks are reduced afterwards);
- the sputter streaks (particles.py write_streaks: Cu atoms / Ar ions in the line, SUS / Cu atoms over the hero
  package, ions / Ti / Cu atoms in the via) are rebuilt every frame with a varying count: they are generated in JS
  by scene.js from the same formulas ('procedural'); their per-particle parameters (drawn with Python's random at
  build time) are written to scene-data.json next to the bake. Their CTRL_level values come from the bake as usual;
- the via filler spheres (a sphere minus the trimming cutter, an EXACT boolean whose topology changes every sample)
  are also 'procedural': scene.js flattens a sphere against the cutter cone per float frame (positions: loc tracks);
- the via plasma is an emission VOLUME (no surface): scene.js draws it with an analytic ray-segment integral;
- share_meshes (the line's meshes are written once for its five shots), dyn_tol 0.5 mm for the baked dynamic meshes.
- exposure: the scene-level -0.85 (setup_render) is every shot's exposure (rt_scene.Shot.exposure).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', '..', 'tools'))
import rt_scene  # noqa: E402
import rt_export  # noqa: E402

sys.modules['scene'] = rt_scene          # rt_export.run() imports the scene module as `scene`

LINE_FX = ['cu_atoms', 'ar_ions']
VIA_FILLERS = ['via_filler%d' % k for k in range(20)]
LINE_SHOTS = ['ext', 'cut', 'clean', 'cut2', 'ext2']


def _tray_objs(k):
    """Tray k's children (line._trays): four frame bars, the tape, 30 substrates p<k>_<i><j> + 30 moulds pm<k>_<i><j>."""
    import line as ln
    nx, ny = ln.PKG_GRID
    return (['tray%d_frame' % k] + ['tray%d_frame.%03d' % (k, i) for i in (1, 2, 3)] + ['tray%d_tape' % k] +
            ['%s%d_%d%d' % (p, k, i, j) for p in ('p', 'pm') for i in range(nx) for j in range(ny)])


RET_CARRIERS = ['ret_carrier%d' % k for k in range(3)]
ROBOT = ['rb_l1', 'rb_c1', 'rb_l2', 'rb_c2', 'rb_quill', 'rb_grip']      # the arm (rb_j1 / rb_j2 swing it at 19-30)


class Offscreen(dict):
    """config light 'no_lightmap' for the given shots: the meshes that are never in the camera's frame during the shot
    (rt_light's own test: bbox corners projected at every frame). rt_light would light them by the irradiance volume
    (and leave them out of the bake's shadows and bounces); in the close line shots (clean, cut2) that is the whole
    line outside the frame (the volume grew to the line's 14 m at 36 cm per probe) and the parts above / beside the
    filmed chamber stopped casting. As 'no_lightmap' they keep casting and get neither lightmap nor volume."""

    def __init__(self, shots):
        super().__init__()
        self.shots = shots

    def get(self, shot, default=None):
        if shot not in self.shots:
            return default if default is not None else []
        if shot not in self:
            import math
            import bpy
            from bpy_extras.object_utils import world_to_camera_view
            from mathutils import Vector
            a, b = [(x[1], x[2]) for x in rt_scene.TIMELINE if x[0] == shot][0]
            S = rt_scene.Scene([shot])
            sh = S.shots[shot]
            scn = bpy.context.scene
            meshes = [o for o in bpy.data.collections['SHOT_' + shot].all_objects if o.type == 'MESH']
            seen = set()
            f = float(a)
            while f <= b + 1e-6:
                scn.frame_current = int(math.floor(f))
                sh.apply(int(round(f)))
                bpy.context.view_layer.update()
                for o in meshes:
                    if o.name in seen or o.hide_render or not o.visible_camera:
                        continue
                    pts = [o.matrix_world @ Vector(c) for c in o.bound_box]
                    co = [world_to_camera_view(scn, sh.cam, q) for q in pts]
                    co = [(c.x * 1200.0, c.y * 900.0) for c in co if c.z > 0]
                    if co and not (max(c[0] for c in co) < 0 or min(c[0] for c in co) > 1200 or
                                   max(c[1] for c in co) < 0 or min(c[1] for c in co) > 900):
                        seen.add(o.name)
                f += 1.0
            self[shot] = [o.name for o in meshes if o.name not in seen and o.visible_camera]
            print('[offscreen] %s: %d of %d meshes never in frame' % (shot, len(self[shot]), len(meshes)))
        return self[shot]


CONFIG = {
    'name': 'lincotech',
    'step': 0.25,
    'procedural': {'ext': LINE_FX, 'cut': LINE_FX, 'clean': LINE_FX, 'cut2': LINE_FX, 'ext2': LINE_FX,
                   'hero': ['hero_sus_atoms', 'hero_cu_atoms'],
                   'via': ['via_ions', 'via_ti_atoms', 'via_cu_atoms'] + VIA_FILLERS},
    'share_meshes': True,       # the line (800 objects) is in five shots: each mesh written once
    # scene.glb size options (FORMAT.md "Download size options"): shared positions, a canonical vertex order for the
    # lightmapped copies of the line's meshes (the five line shots then differ only in their rtLM), float32 JSON
    'dedupe_pos': True, 'lm_canon': True, 'json_f32': True,
    # light ray visibility (VSheen: glossy only) + light linking (rims off the tape, ...): with the baked lighting the
    # player still evaluates the lights' highlights (their diffuse light is in the bake), and scene.js' per-object
    # light gains inside the closed chambers (M.rt.lightGain) need the per-material light masks
    'features': ['lightMask'],
    'dyn_tol': 0.0005,          # dynamic meshes (hero films / cut-aways, via films): samples lerp needs, 0.5 mm
    'edge_fade': 0.06,
    # Cycles-baked lighting (tools/rt_light.py): bake frame per shot = a frame where (nearly) everything of the shot
    # is in place and lit as usual (the animated lights are separate layers whatever the frame)
    'light': {
        # ext: tray A still in the glass module (it rides into chamber 1 at 26-36.5: irradiance volume), door up;
        # cut / clean: the trays before / after the index step (61-67); cut2: tray C at rest under the Cu target
        # (the camera dives into its package P* at 100-112); hero: films grown, corner carved, CSection on; board:
        # the can lifted (it is a mover either way: left out of the bake's shadows); ext2 / via: final state
        'frames': {'ext': 10, 'cut': 58, 'clean': 72, 'cut2': 104, 'hero': 132, 'board': 150, 'ext2': 174,
                   'via': 217},
        'size': 2048, 'samples': 512,
        # the return-conveyor carriers under the deck creep 0.012 m per frame for the whole sequence (behind the doors
        # or in the dark pump bay): lightmapped as static, so the irradiance volume only needs to cover what really
        # travels (tray A and the robot arm in ext); tray C reciprocates +-0.2 m under the Cu target (79-102) and is
        # at rest at the bake frame and over the dive: lightmapped (a volume probe grid is far too coarse at 0.3 m)
        'static': {**{s: RET_CARRIERS for s in LINE_SHOTS}, 'cut2': RET_CARRIERS + ['tray2'] + _tray_objs(2)},
        # ext: all of tray A rides from the lit module into the dark chamber 1 (its long frame bars and tape stand
        # still for just over half the shot: they would keep the module's light); the entrance door drops in front of
        # the valve face at 36-39.5 (as a mover it leaves no frozen shadow there)
        # (ext2 reuses ext's lightmap: what moves in ext is lit by ext2's own volume there too)
        'mover': {'ext': _tray_objs(0) + ['entrance_door'], 'ext2': _tray_objs(0) + ['entrance_door'] + ROBOT},
        # the irradiance volume: up to 40 probes along the longest axis (ext: the module + chamber 1, ~9 cm); ext and
        # via keep 8000 probes (via at 1500: +0.1 vs Cycles), the others 1500 (every shot with a volume is named here,
        # or it falls back to 6000)
        'vol_res': 40, 'vol_max': {'ext': 8000, 'hero': 1500, 'board': 1500, 'ext2': 1500, 'via': 8000},
        # WebP quality per image kind (layers keep the default 88): the bright white line shows lightmap coding noise
        # more than the other pages, so 85 rather than 80
        'quality': {'lm': 85, 'm': 85, 'ao': 75, 'catcher': 80},
        # clean / cut2 are close views of one or two chambers: only what is ever in frame is lightmapped (the rest still
        # casts shadows and bounces light in the bake), so the atlas goes to the filmed chamber
        'no_lightmap': Offscreen(['clean', 'cut2']),
        # AO reach of the line shots (the default, 8 % of the 12 m line, is ~1 m: the chamber interiors, the pump bay
        # and the module would lose all their reflections, which scene.js' ENVS shape to Cycles' look): grooves,
        # roller gaps, packages on the tape, corners only
        'ao_dist': {s: 0.2 for s in LINE_SHOTS},
        # the shadow-catcher floors: the baked shadow covers 8 x the casters' footprint each way (clamped to the floor):
        # the line's soft rig shadow reaches ~4 m behind and in front of the 1.3 m deep line (the old line-shadow PNGs),
        # the board's and the via's floors are covered whole
        'catcher_margin': 8.0,
        # the process-light layers (heater, clean / sputter plasmas, CSection / CDepo, VPlasma / VDepo) are weak next to
        # the studio rig: each is baked with only its own lights on, so its noise is its own, not the base lighting's
        'layer_isolate': True,
        # light linking on the bake copies (rt_light.link_like): the close-up rims and the deposition glow leave the
        # hero's tape out, every close / via light but the top one leaves the shadow-catcher floors out, VSheen lights
        # only the via's metals
        'linking': True,
        # ext2 shows the same line under the same rig as ext (shell on, chambers closed; the trays one pitch further
        # on, inside the closed chambers): ext's lightmap, AO, layers and floor shadow, and its meshes are shared
        'reuse': {'ext2': 'ext'},
    },
}


def scene_data():
    """What scene.js needs besides the bake, read from the scene's own modules: the dissolve table (scene.DISSOLVES via
    rt_scene.PAIRS), the per-particle parameters of every streak set (drawn with Python's seeded random at build
    time), the via filler spheres (via._fillers specs) and the via geometry constants."""
    LS = rt_scene.LS
    LS.build()
    st = LS.STATE
    import particles as pt
    import via as vi

    def v3(v):
        return [round(float(x), 6) for x in v]
    fx, close, via = st['fx'], st['close'], st['via']
    return {
        'note': 'generated by blender-source/lincotech/blender/export_rt.py from scene.py / particles.py / closeup.py / '
                'via.py; read by company/lincotech/rt/scene.js',
        'dissolves': [[f0, f1, a, b, mode] for (f0, f1, a, b, mode) in rt_scene.PAIRS],
        'ring': pt.RING,
        'line': {'fx_on': pt.FX_ON,
                 # (p0 xyz, p1 xyz, T, phase, f_on, s)
                 'atoms': [v3(p0) + v3(p1) + [T, ph, fo, s] for (p0, p1, T, ph, fo, s) in fx.atom_p],
                 'ions': [v3(p0) + v3(p1) + [T, ph, fo, s] for (p0, p1, T, ph, fo, s) in fx.ion_p]},
        'hero': {'atoms': [v3(p0) + v3(p1) + [T, ph, fo, s] for (p0, p1, T, ph, fo, s) in close.atom_p]},
        'via': {
            # (p0 xyz, p1 xyz, T, phase, s); f_on per set from T
            'ions': [v3(p0) + v3(p1) + [T, ph, s] for (p0, p1, T, ph, s) in via.ion_p],
            'atoms': [v3(p0) + v3(p1) + [T, ph, s] for (p0, p1, T, ph, s) in via.atom_p],
            'T': {k: list(v) if isinstance(v, tuple) else v for k, v in vi.T.items()},
            'O': v3(vi.VIA_O), 'RT': vi.RT, 'RB': vi.RB, 'ZT': vi.ZT, 'ZB': vi.ZB,
            'trim': [vi.TRIM_P0, vi.TRIM_P1],
            # filler spheres: object name, radius R (uv sphere 20 x 12)
            'fillers': [[ob.name, R] for (ob, th, z, R, d0, rad, half) in via.fillers],
            # plasma volume (via.mat_plasma_volume + the revolved solid in via.build)
            'plasma': {'color': [0.36, 0.32, 1.0], 'strength': 3.2, 'z0': vi.ZB + 0.006, 'z1': vi.ZT - 0.004,
                       'r0': vi.RB - 0.012, 'r1': vi.RT - 0.012},
        },
    }


# The line's floor shadow (LineFloor, a Cycles shadow catcher lit by the whole studio rig: a broad soft shadow
# to the back-right from the big Key plus a skirt in front of the base from the lights behind) is static in the line
# shots. It is baked once per line view as the catcher's own alpha: one small Cycles render from an orthographic
# camera straight down, with every object but the floor hidden from camera rays (they still cast shadows), so the
# film alpha = Cycles' shadow-catcher alpha. scene.js lays it on a plane (line-shadow-<view>.png, rows from -y up).
SHADOW_AREA = (-16.0, 16.0, -12.0, 12.0)          # x0, x1, y0, y1 (m), around the line (x -6.3 .. 5.4)
SHADOW_RES = (320, 240)
SHADOW_VIEWS = {'ext': 10.0, 'cut': 60.0}         # ext / ext2 and cut / cut2 (the cut views have no front shell)


def bake_line_shadow(out, samples=96):
    import bpy
    import numpy as np
    LS = rt_scene.LS
    scene = LS.build()
    bpy.app.handlers.frame_change_pre.clear()
    scene.render.threads_mode = 'FIXED'
    scene.render.threads = 2
    x0, x1, y0, y1 = SHADOW_AREA
    cd = bpy.data.cameras.new('ShadowCam')
    cd.type = 'ORTHO'
    cd.sensor_fit = 'HORIZONTAL'
    cd.ortho_scale = x1 - x0
    cd.clip_start, cd.clip_end = 1.0, 200.0
    cam = bpy.data.objects.new('ShadowCam', cd)
    scene.collection.objects.link(cam)
    meta = {}
    for view, f in SHADOW_VIEWS.items():
        LS.apply_frame(scene, f, view)
        scene.camera = cam
        cam.location = ((x0 + x1) / 2, (y0 + y1) / 2, 60.0)
        cam.rotation_euler = (0.0, 0.0, 0.0)
        hidden = []
        for ob in scene.objects:
            if ob.name != 'LineFloor' and ob.type in ('MESH', 'CURVE', 'VOLUME') and ob.visible_camera:
                ob.visible_camera = False
                hidden.append(ob)
        c = scene.cycles
        c.samples = samples
        c.use_adaptive_sampling = False
        c.use_denoising = False
        scene.render.resolution_x, scene.render.resolution_y = SHADOW_RES
        scene.render.film_transparent = True
        path = os.path.join(out, '_shadow_%s.exr' % view)
        scene.render.image_settings.file_format = 'OPEN_EXR'
        scene.render.image_settings.color_mode = 'RGBA'
        scene.render.filepath = path
        bpy.ops.render.render(write_still=True)
        for ob in hidden:
            ob.visible_camera = True
        img = bpy.data.images.load(path)
        w, h = img.size
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)            # rows bottom (-y) to top (+y): what scene.js wants (row 0 = -y)
        a = px.reshape(h, w, 4)[:, :, 3]
        bpy.data.images.remove(img)
        os.remove(path)
        # 3x3 box blur against the remaining sampling noise (the shadow is soft at this scale: 10 cm per pixel)
        p = np.pad(a, 1, mode='edge')
        a = sum(p[i:i + h, j:j + w] for i in range(3) for j in range(3)) / 9.0
        q = np.clip(np.round(a * 255.0), 0, 255).astype(np.uint8)
        im = bpy.data.images.new('line_shadow_' + view, w, h, alpha=False)
        g = np.repeat(q.astype(np.float32)[:, :, None] / 255.0, 4, axis=2)
        g[:, :, 3] = 1.0
        im.pixels.foreach_set(g[::-1].ravel())    # Blender writes row 0 at the bottom of the file: flip so the FILE's first row = -y
        im.filepath_raw = os.path.join(out, 'line-shadow-%s.png' % view)
        im.file_format = 'PNG'
        im.save()
        meta[view] = {'max': round(float(a.max()), 3), 'mean': round(float(a.mean()), 4)}
        print('[line shadow]', view, f, meta[view])
    return meta


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(HERE, '..', '..', '..', 'lincotech', 'rt'))
    ap.add_argument('--only', default='')
    ap.add_argument('--step', type=float, default=0.0)
    ap.add_argument('--data-only', action='store_true')
    ap.add_argument('--line-shadow', action='store_true', help='(obsolete with the baked lighting: the catchers are baked by rt_light) only bake line-shadow-<view>.png')
    a = ap.parse_args(argv)
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    if a.line_shadow:
        bake_line_shadow(out)
        return
    only = a.only.split(',') if a.only else None
    with open(os.path.join(out, 'scene-data.json'), 'w') as fh:
        json.dump(scene_data(), fh, separators=(',', ':'))
    if a.data_only:
        return
    cfg = dict(CONFIG)
    if only:
        cfg['only'] = only
    if a.step:
        cfg['step'] = a.step
    rt_export.run(HERE, out, cfg)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
