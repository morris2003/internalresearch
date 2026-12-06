"""AMC (山太士, 3595) hero sequence: timeline of shots and scene assembly (membrane pattern).

The sequence is a list of SHOTS. Each shot is a self-contained set (own collection, camera and
lights) built by a module in stages/. A shot's apply(f) poses everything for the GLOBAL frame f
directly from the frame number (no keyframes, no simulation), so any frame can be rendered alone
in its own process. Where two shot ranges overlap, the frame is a cross-dissolve: render_seq.py
renders both shots and blends them (premultiplied alpha) with the weight from plan(f).

    python scene.py --list                 # print the stage / shot table and dissolve frames
    python scene.py --save x.blend --frame 120   # build all shots, pose frame 120 and save

Frames are 4:3 (1200 x 900 final), RGBA with transparent film, AgX view transform.
"""
import argparse
import importlib
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bpy  # noqa: E402

from lib import common as C  # noqa: E402

FRAME_START, FRAME_END = 0, 207

# Stages (one page caption each): (n, from, to, key, name, what the key frame shows). DIRECTOR.md section 2.
STAGES = [
    (1,   0,  17,   9, 'film family',   'White roll on a steel shaft unwinds a tail that splays into liner / adhesive / base; pastel clean sheets fanned, grey balance film arc, glossy black roll'),
    (2,  18,  41,  33, 'coating line',  'Whole R2R line 3/4: clear PET unwinds, comma coater lays a glossy amber band, UV (violet) then oven (warm) tunnel cures it matte, liner laminated, slitter cuts 5 strips onto 5 white rolls'),
    (3,  42,  65,  62, 'probe cleaning', 'Section of the lavender clean sheet (4 layers): three probe tips withdraw, their debris stays in the cleaning layer, tips come out clean'),
    (4,  66,  91,  88, 'grind + metal', 'Thinned wafer (clear BG tape under it, bumps in the tape) under violet plasma; its back turns mirror silver'),
    (5,  92, 113, 108, 'dicing + pick', 'Diced wafer on pale-blue UV tape in a steel ring frame, faint violet in the kerfs; a collet lifts one die off a small tape tent'),
    (6, 114, 139, 126, 'TBDB on glass', 'Square pale-cyan glass carrier fully covered by glossy black film; a 5x5 array of dies landing on it, pick head over the last one; no heat yet'),
    (7, 140, 163, 160, 'RDL + balance', 'Two panels side by side with copper RDL on top: left has the grey-silver balance film under the glass and is flat, right has none and is domed'),
    (8, 164, 183, 173, 'laser de-bond', 'Violet laser line scanning a serpentine through the glass; scanned rows of the black release layer have turned hazy charcoal, the rest is glossy black'),
    (9, 184, 207, 190, 'final test',    'Handler presses a lavender clean pad into the pogo-pin test socket; trays beside; ends on the full compute tray'),
]

# Shot ranges (inclusive). Overlapping ranges are 5-frame 2D cross-dissolves (0.5 at the middle frame).
TIMELINE = [
    ('products',   0,  20), ('coat',    16,  44), ('prober',  40,  57), ('section', 53,  68),
    ('grind',     64,  84), ('metal',   80,  94), ('dice',    90, 116), ('carrier', 112, 142),
    ('rdl',      138, 166), ('debond', 162, 186), ('ft',     182, 198), ('tray',    194, 207),
]

# Registered dissolve frames (review 4 #9, qa.py REG): (first, last, mode, tolerance). Both shots expose
# reg_points(f) (world points of the registered part); render_seq.py writes their projected boxes to
# <out>/.reg/. 'bbox': all four sides within tol (frame fractions); 'centre': box centres within tol.
REGISTERED = [(80, 84, 'bbox', 0.02), (90, 94, 'bbox', 0.02), (162, 164, 'centre', 0.05)]

# shot name -> (module, build kwargs)
SHOT_MODULES = {
    'products': ('stages.s1_products', {}),
    'coat': ('stages.s2_coat', {}),
    'prober': ('stages.s3_prober', {}),
    'section': ('stages.s3_section', {}),
    'grind': ('stages.s4_grind', {'variant': 'grind'}),
    'metal': ('stages.s4_grind', {'variant': 'metal'}),
    'dice': ('stages.s5_dice', {}),
    'carrier': ('stages.s6_carrier', {}),
    'rdl': ('stages.s7_rdl', {}),
    'debond': ('stages.s8_debond', {}),
    'ft': ('stages.s9_ft', {}),
    'tray': ('stages.s9_tray', {}),
}


def plan(f):
    """[(shot, weight)] for global frame f; weights sum to 1."""
    active = [(i, s, a, b) for i, (s, a, b) in enumerate(TIMELINE) if a <= f <= b]
    if not active:
        raise ValueError('frame %d outside timeline' % f)
    if len(active) == 1:
        return [(active[0][1], 1.0)]
    (i0, s0, a0, b0), (i1, s1, a1, b1) = active[0], active[1]
    # overlap a1..b0 : weight of the incoming shot rises from >0 to <1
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


class Scene:
    """Holds every built shot and switches between them."""

    def __init__(self, shot_names):
        bpy.ops.wm.read_factory_settings(use_empty=True)
        self.scene = bpy.context.scene
        # 4:3 before building, so build-time framing (fit_frac) sees the final aspect
        self.scene.render.resolution_x, self.scene.render.resolution_y = 1200, 900
        build_world()
        self.shots = {}
        for name in shot_names:
            modname, kw = SHOT_MODULES[name]
            mod = importlib.import_module(modname)
            coll = bpy.data.collections.new('SHOT_' + name)
            self.scene.collection.children.link(coll)
            self.shots[name] = mod.build(coll, **kw)
            self.shots[name].name = name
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
    c.max_bounces = 10
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transmission_bounces = 6
    c.transparent_max_bounces = 16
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
    a = ap.parse_args(argv)
    if a.list:
        for st in STAGES:
            print('stage %d  %3d-%3d key %3d  %-16s %s' % st)
        for f in range(FRAME_START, FRAME_END + 1):
            p = plan(f)
            if len(p) > 1:
                print('  dissolve f%03d  %s %.2f + %s %.2f' % (f, p[0][0], p[0][1], p[1][0], p[1][1]))
        return
    names = shots_for_frames([a.frame])
    S = Scene(names)
    setup_render(S.scene)
    S.activate(names[-1], a.frame)
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=a.save)
        print('saved', a.save)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else sys.argv[1:])
