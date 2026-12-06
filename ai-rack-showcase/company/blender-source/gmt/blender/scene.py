"""GMT Global (4573) hero sequence: timeline of shots and scene assembly.

The sequence is a list of SHOTS. Each shot is a self-contained set (own collection, camera and
lights) built by a module in stages/. A shot's apply(f) poses everything for the GLOBAL frame f
directly from the frame number (no keyframes, no simulation), so any frame can be rendered alone
in its own process. Where two shot ranges overlap, the frame is a cross-dissolve: render_seq.py
renders both shots and blends them (premultiplied alpha) with the weight from plan(f).

    python scene.py --list                       # stage / shot table and dissolve frames
    python scene.py --save x.blend --frame 120   # build the shots of frame 120, pose it and save

Frames are 4:3 (1200 x 900 final), RGBA with transparent film, AgX view transform.
Architecture copied from the approved membrane/blender/scene.py.
"""
import argparse
import importlib
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402

from lib import common as C  # noqa: E402

FRAME_START, FRAME_END = 0, 203

# (id, from, to, key, title, what the key frame shows)
STAGES = [
    ('S1', 0, 19, 11, '耦光機台全景', 'Tx FAU Aligner exterior: lamp turns green, monitors and interior light on, homing move'),
    ('S2', 20, 55, 34, '六軸精密平台', '6-axis stack X/Y/Z + thetaY/thetaZ moves (thetaX static); linear-guide cut-away; stack next to a hexapod'),
    ('S3', 56, 77, 68, '上料與視覺粗定位', 'carrier slides in, gripper picks the FAU, vision outlines converge, FAU stops before the chip, probe touch'),
    ('S4', 78, 93, 88, '通電點亮', 'laser on, light runs along 8 waveguides, beams leave the facet, FAU not yet aligned'),
    ('S5', 94, 115, 109, '找光：螺旋掃描', 'FAU spirals in the YZ plane, trail, cores flare at the hit'),
    ('S6', 116, 135, 131, '對準：爬到最亮點', 'circular dither converges, angles and gap corrected, all 8 channels bright'),
    ('S7', 136, 159, 152, '鎖光：點膠與 UV 固化', 'needle, glue drop wicks along the gap, three UV heads cure it (violet), cyan glows steady'),
    ('S8', 160, 177, 166, '組成 1.6T 光收發模組', '1.6T module board: DSP, TIA + PD + FAU, SiPh on substrate + FAU, two ribbons'),
    ('S9', 178, 203, 200, '下一步：CPO 光引擎', 'switch substrate with 16 optical engines, then a 2D fibre block coupling vertically into a grating grid'),
]

# Shot ranges (inclusive). Overlaps are 5-frame cross-dissolves, midpoint = stage start.
# REVIEW1 item 9: stack 18-39 (moves end at 34, hold), rail 35-50 (6 pure rail frames 40-45), pair 46-58
# (hexapod move 49-56). The S2 key moves 35 -> 34 (35 is now the first stack -> rail dissolve frame).
TIMELINE = [
    ('ext', 0, 22),
    ('stack', 18, 39),
    ('rail', 35, 50),
    ('pair', 46, 58),
    ('load', 54, 80),
    ('micro', 76, 162),
    ('module', 158, 180),
    ('cpo', 176, 192),
    ('oe', 188, 203),
]

# shot name -> (module, build kwargs)
SHOT_MODULES = {
    'ext': ('stages.s1_ext', {}),
    'stack': ('stages.s2_bench', {'variant': 'stack'}),
    'rail': ('stages.s2_rail', {}),
    'pair': ('stages.s2_bench', {'variant': 'pair'}),
    'load': ('stages.s2_bench', {'variant': 'load'}),
    'micro': ('stages.s4_micro', {}),
    'module': ('stages.s8_module', {}),
    'cpo': ('stages.s9_cpo', {'variant': 'cpo'}),
    'oe': ('stages.s9_cpo', {'variant': 'oe'}),
}

# REVIEW2 item 5: partly transparent hard surfaces (alpha fades) stay grainy at the base sample count (the
# denoiser does not clean partial-alpha pixels): these frames render with a multiple of the samples. A pure
# function of the frame number, so every frame stays reproducible.
SAMPLE_BOOST = [((62, 67), 2), ((141, 148), 3), ((149, 162), 2), ((187, 193), 2)]
# REVIEW4 item 7: 149-155 added (x2): the cured bead's glossy-transparent mix sparkled at final quality on 149-156
# (the time fades of the nest and the UV heads now mix with HOLDOUT, which removed most of the grain by itself;
# the boost still covers the glossy-transparent glue drop / wet bead 141-148 and the oe glass fade-in)


def sample_boost(f):
    for (a, b), k in SAMPLE_BOOST:
        if a <= f <= b:
            return k
    return 1


KEYS = [s[3] for s in STAGES]
MIDPOINTS = [20, 37, 48, 56, 78, 160, 178, 190]
PEAKS = [5, 66, 70, 109, 131, 150, 166, 200]


def plan(f):
    """[(shot, weight)] for global frame f; weights sum to 1."""
    active = [(i, s, a, b) for i, (s, a, b) in enumerate(TIMELINE) if a <= f <= b]
    if not active:
        raise ValueError('frame %d outside timeline' % f)
    if len(active) == 1:
        return [(active[0][1], 1.0)]
    if len(active) > 2:
        raise ValueError('frame %d has three shots active' % f)
    (i0, s0, a0, b0), (i1, s1, a1, b1) = active[0], active[1]
    t = (f - a1 + 1) / float(b0 - a1 + 2)
    w = C.smoothstep(t)
    if s0 == s1:
        return [(s0, 1.0)]
    return [(s0, 1.0 - w), (s1, w)]


def shots_for_frames(frames):
    need = []
    for f in frames:
        for s, _ in plan(f):
            if s not in need:
                need.append(s)
    return need


def stage_of(f):
    for st in STAGES:
        if st[1] <= f <= st[2]:
            return st[0]
    return '?'


class Scene:
    """Holds every built shot and switches between them."""

    def __init__(self, shot_names):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        setup_render(self.scene)
        build_world()
        self.shots = {}
        for name in shot_names:
            modname, kw = SHOT_MODULES[name]
            mod = importlib.import_module(modname)
            coll = bpy.data.collections.new('SHOT_' + name)
            self.scene.collection.children.link(coll)
            self.shots[name] = mod.build(coll, **kw)
            self.shots[name].name = name
        # REVIEW1 item 15: no emissive surface is a light source here (lamps do the lighting); keeping emitters
        # out of Cycles' light tree makes every frame independent of the process' memory / creation order
        # (per-frame emissive meshes had made frames differ by up to 19/255 between processes)
        for m in bpy.data.materials:
            m.cycles.emission_sampling = 'NONE'
        self.current = None

    def activate(self, name, f):
        vl = bpy.context.view_layer
        for lc in vl.layer_collection.children:
            lc.exclude = (lc.name != 'SHOT_' + name)
        shot = self.shots[name]
        self.scene.camera = shot.cam
        self.scene.frame_current = f
        shot.apply(f)
        self.scene.view_settings.exposure = getattr(shot, 'exposure', 0.0)
        self.scene.cycles.film_transparent_glass = getattr(shot, 'transparent_glass', True)
        self.current = name
        vl.update()


def build_world():
    """Dark studio gradient seen only in glossy reflections; it lights nothing diffusely."""
    w = bpy.data.worlds.new('Studio')
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    N, L = nt.nodes, nt.links
    out = N.new('ShaderNodeOutputWorld')
    bg = N.new('ShaderNodeBackground')
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])
    rn = N.new('ShaderNodeValToRGB')
    cr = rn.color_ramp
    cr.elements[0].position = 0.35
    cr.elements[0].color = (0.004, 0.005, 0.007, 1)
    cr.elements[1].position = 0.85
    cr.elements[1].color = (0.035, 0.038, 0.046, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1.0
    mr.inputs['From Max'].default_value = 1.0
    L.new(sep.outputs['Z'], mr.inputs['Value'])
    L.new(mr.outputs['Result'], rn.inputs['Fac'])
    L.new(rn.outputs['Color'], bg.inputs['Color'])
    lp = N.new('ShaderNodeLightPath')
    L.new(lp.outputs['Is Glossy Ray'], bg.inputs['Strength'])
    L.new(bg.outputs['Background'], out.inputs['Surface'])


def setup_render(scene, samples=24, res=(1200, 900)):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.02
    c.use_denoising = True
    c.denoiser = 'OPENIMAGEDENOISE'
    c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.denoising_prefilter = 'ACCURATE'
    c.max_bounces = 12
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transmission_bounces = 10
    c.transparent_max_bounces = 32
    c.min_transparent_bounces = 32      # no Russian roulette on transparent layers: deterministic alpha (no grain on the light page)
    c.volume_bounces = 0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 0.6
    c.sample_clamp_indirect = 3.0
    c.seed = 7
    c.use_animated_seed = False
    c.film_transparent_glass = True
    c.film_transparent_roughness = 0.35
    c.pixel_filter_type = 'BLACKMAN_HARRIS'
    c.filter_width = 1.6
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = False
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.image_settings.compression = 40
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.render.threads_mode = 'AUTO'
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--list', action='store_true')
    ap.add_argument('--save', default='')
    ap.add_argument('--frame', type=int, default=0)
    ap.add_argument('--shot', default='')
    a = ap.parse_args(argv)
    if a.list:
        print('GMT hero sequence: frames %d-%d (%d)' % (FRAME_START, FRAME_END, FRAME_END - FRAME_START + 1))
        for st in STAGES:
            print('%s  %3d-%3d  key %3d  %-14s %s' % st)
        print('shots:')
        for s, a0, b0 in TIMELINE:
            print('  %-7s %3d-%3d  %s' % (s, a0, b0, SHOT_MODULES[s][0]))
        n2 = 0
        for f in range(FRAME_START, FRAME_END + 1):
            p = plan(f)
            if len(p) > 1:
                n2 += 1
                print('  dissolve f%03d  %s %.3f + %s %.3f' % (f, p[0][0], p[0][1], p[1][0], p[1][1]))
        print('%d dissolve frames (two renders each)' % n2)
        return
    names = [a.shot] if a.shot else shots_for_frames([a.frame])
    S = Scene(names)
    S.activate(names[-1], a.frame)
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=a.save)
        print('saved', a.save)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
