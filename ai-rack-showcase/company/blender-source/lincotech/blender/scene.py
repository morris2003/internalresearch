"""Lincotech CORONA sputtering system: scroll-sequence scene for Cycles.

Builds the whole scene from the owner's GLB (materials, studio lights, camera,
shadow catcher, animation) so every render starts from the same state.

The GLB holds two roots at the origin: 'Product' (the CORONA machine) and
'Detail' (an illustrated SiP package with a lifted conformal-shield shell).
Here the package is scaled down onto the load-station tray, the shield shell
is seated on the moulded body, and the shield 'grows' over the top and side
walls in stage D through a coverage front in its material. For the close-ups
the machine (and the tray under the package) dissolves through a soft 3D
island around the tray. The island is never seen growing or shrinking: the frames of the
push-in and the pull-back are rendered with and without the machine and cross-dissolved in
2D (render_seq.py --island far|near, then blend_frames.py).

    python scene.py                        # build and save corona_seq.blend next to this file
    python scene.py --check-framing        # per frame: island, vignette, bounds of what is visible

render_seq.py imports build() from here.
"""
import argparse
import math
import os
import sys

import bpy  # must be imported before bmesh
import bmesh
from mathutils import Vector

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_GLB = os.path.normpath(os.path.join(HERE, '..', 'src', 'model.glb'))

FRAME_START, FRAME_END = 0, 95

# Stage table (inclusive frame ranges) - used by the report and by the page writer.
STAGES = [
    (0, 21, 'Slow turn around the CORONA exterior: process cabinets with stainless upper housings, load station, console and stack light'),
    (22, 39, 'Camera cranes in to the load station and its tray; the rest of the line fades away'),
    (40, 55, 'Close-up of the illustrated SiP package on the tray (black mould body, green substrate, gold contacts); the tray fades and the package floats'),
    (56, 73, 'Illustration: a metal film sweeps across the top and down the side and rear walls while the camera rises to a three-quarter view'),
    (74, 95, 'Pull back to the whole machine, which reassembles around the tray; the shielded package sits silver on it'),
]

# ---------------------------------------------------------------- constants
ACCENT_CYAN = (0.27, 0.80, 0.85)      # linear-ish #8ce6ed
ACCENT_VIOLET = (0.58, 0.47, 1.00)    # linear-ish #c9b7ff

FLOOR_Z = -0.894           # underside of the station pads
TRAY_TOP = 0.592           # top face of 'Tray plate'
TRAY_XY = (2.27, 0.0)
PKG_SCALE = 0.26           # illustrated package on the tray (GLB package is 3.1 units long)
PKG_BOTTOM = -0.394        # lowest point of the solder connections, package space
SHIELD_DROP = 0.226        # GLB shield shell floats 0.228 above the moulding; seat it (2 mm gap stays)

# coverage field of the shield, in package space (after seating)
SH_TOP_Z = 0.302           # underside of the top film
SH_WALL_H = 0.377          # from the top film down to the substrate surface (z = -0.075)
SH_X = 1.48
SH_WALL_W = 0.35           # how much 'later' the foot of a wall is covered than its top edge
SH_DMAX = 1.0 + SH_WALL_W

ISLAND_FAR = 6.6           # dissolve radius that just leaves the whole machine opaque
ISLAND_MID = 2.2           # framing subject at the end of stage B: load station, console, tray
ISLAND_NEAR = 0.02         # close-ups: nothing of the machine remains, the package floats
ISLAND_SHAPE = (1.0, 1.0, 1.0)
ISLAND_BAND = 1.15        # soft edge of the dissolve, as a multiple of the radius
# The close-ups are reached by a 2D cross-dissolve, never by a visible 3D cut (a growing or
# shrinking sphere reads as a porthole on the page): frames inside FADE_IN / FADE_OUT are
# rendered twice, once with the whole machine (render_seq.py --island far) and once with the
# package alone (--island near), and blend_frames.py mixes the two by machine_fade(f).
ISLAND_MODE = None        # None = automatic; 'far' / 'near' force one side (render_seq.py --island)
FADE_IN, FADE_OUT = (45, 53), (76, 84)
VIG_ENABLED = False       # the 2D radial vignette left an oval cut-out on the page; the page canvas
                          # and render_seq.py's edge fade already soften the frame edges
TRAY_CATCHER_Z = 0.5435    # local shadow catcher just under the tray plate (hidden while it is opaque)

SHADOW_SPOT_W = 9000.0     # spot that draws the contact shadow (lights the catcher only)
FLOOR_LIFT = 7000.0        # unshadowed light on the catcher: higher = lighter contact shadow


# ---------------------------------------------------------------- helpers
def smootherstep(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6 - 15) + 10)


def ramp(f, a, b):
    """Eased 0..1 between frames a and b."""
    if b <= a:
        return 1.0 if f >= b else 0.0
    return smootherstep((f - a) / (b - a))


def lerp(a, b, t):
    return a + (b - a) * t


def weld_bevel(obj, width, segments=3, angle=40.0, smooth_angle=35.0):
    """Merge the GLB's split vertices, round the hard edges (real bevel geometry, so the
    edges catch highlights) and shade smooth by angle."""
    me = obj.data
    if me.has_custom_normals:
        with bpy.context.temp_override(object=obj, active_object=obj, selected_objects=[obj]):
            bpy.ops.mesh.customdata_custom_splitnormals_clear()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-5)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    closed = all(e.is_manifold for e in bm.edges)
    if closed and width > 0:
        lim = math.radians(angle)
        edges = [e for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0.0) > lim]
        if edges:
            bmesh.ops.bevel(bm, geom=edges, offset=width, offset_type='OFFSET', segments=segments,
                            profile=0.5, affect='EDGES', clamp_overlap=True)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    me.set_sharp_from_angle(angle=math.radians(smooth_angle))
    me.update()
    return closed


# ---------------------------------------------------------------- materials
def _nodes(mat):
    mat.use_nodes = True
    nt = mat.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    return nt, nt.nodes, nt.links


def control_value(nt, name, value):
    n = nt.nodes.new('ShaderNodeValue')
    n.name = n.label = name
    n.outputs[0].default_value = value
    return n


def math_node(N, L, op, a, b=None, clamp=False):
    n = N.new('ShaderNodeMath')
    n.operation = op
    n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None:
            continue
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = v
        else:
            L.new(v, n.inputs[i])
    return n.outputs[0]


def mat_pbr(name, color, metal=0.0, rough=0.5, spec=0.5, coat=0.0, coat_rough=0.06,
            rough_var=0.0, stretch=(1.0, 1.0, 1.0), noise_scale=30.0, bump=0.0, bump_dist=0.004,
            aniso=0.0, emission=None, emission_strength=0.0, sheen=0.0):
    """Principled material with optional noise-driven roughness variation and micro bump.

    `stretch` scales the object-space coordinates before the noise, so (1, 60, 60) gives
    streaks running along X (brushed metal)."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (*color, 1)
    p.inputs['Metallic'].default_value = metal
    p.inputs['Roughness'].default_value = rough
    p.inputs['Specular IOR Level'].default_value = spec
    if coat:
        p.inputs['Coat Weight'].default_value = coat
        p.inputs['Coat Roughness'].default_value = coat_rough
    if aniso:
        p.inputs['Anisotropic'].default_value = aniso
    if sheen:
        p.inputs['Sheen Weight'].default_value = sheen
        p.inputs['Sheen Roughness'].default_value = 0.4
    if emission is not None:
        p.inputs['Emission Color'].default_value = (*emission, 1)
        p.inputs['Emission Strength'].default_value = emission_strength
    if rough_var or bump:
        tc = N.new('ShaderNodeTexCoord')
        mp = N.new('ShaderNodeMapping')
        mp.inputs['Scale'].default_value = stretch
        L.new(tc.outputs['Object'], mp.inputs['Vector'])
        nz = N.new('ShaderNodeTexNoise')
        nz.inputs['Scale'].default_value = noise_scale
        nz.inputs['Detail'].default_value = 6.0
        nz.inputs['Roughness'].default_value = 0.6
        L.new(mp.outputs['Vector'], nz.inputs['Vector'])
        if rough_var:
            mr = N.new('ShaderNodeMapRange')
            mr.inputs['From Min'].default_value = 0.3
            mr.inputs['From Max'].default_value = 0.7
            mr.inputs['To Min'].default_value = max(0.02, rough - rough_var)
            mr.inputs['To Max'].default_value = rough + rough_var
            L.new(nz.outputs['Fac'], mr.inputs['Value'])
            L.new(mr.outputs['Result'], p.inputs['Roughness'])
        if bump:
            bp = N.new('ShaderNodeBump')
            bp.inputs['Strength'].default_value = bump
            bp.inputs['Distance'].default_value = bump_dist
            L.new(nz.outputs['Fac'], bp.inputs['Height'])
            L.new(bp.outputs['Normal'], p.inputs['Normal'])
    L.new(p.outputs['BSDF'], out.inputs['Surface'])
    return mat


def mat_screen(name):
    """Powered touch screen: dark glass with a soft cyan-blue gradient glow (no UI, no logo)."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (0.004, 0.006, 0.01, 1)
    p.inputs['Roughness'].default_value = 0.05
    p.inputs['Coat Weight'].default_value = 1.0
    p.inputs['Coat Roughness'].default_value = 0.02
    tc = N.new('ShaderNodeTexCoord')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Generated'], sep.inputs[0])
    cr = N.new('ShaderNodeValToRGB')
    cr.color_ramp.elements[0].position = 0.0
    cr.color_ramp.elements[0].color = (0.02, 0.10, 0.22, 1)
    cr.color_ramp.elements[1].position = 1.0
    cr.color_ramp.elements[1].color = (0.10, 0.42, 0.50, 1)
    L.new(sep.outputs['Z'], cr.inputs['Fac'])
    L.new(cr.outputs['Color'], p.inputs['Emission Color'])
    p.inputs['Emission Strength'].default_value = 1.6
    L.new(p.outputs['BSDF'], out.inputs['Surface'])
    return mat


def mat_shield(name, pkg_empty):
    """Deposited shield (illustration). Visible where the coverage field d < CTRL_progress.

    The front sweeps along the package's long axis (-X to +X), the way a tray of an inline
    system passes under the cathodes: d = 0..1 across the top, plus a lag that grows down
    each wall (so a wall is coated from its top edge to its foot). A thin cyan band glows
    just behind the moving front while CTRL_glow > 0."""
    mat = bpy.data.materials.new(name)
    nt, N, L = _nodes(mat)
    out = N.new('ShaderNodeOutputMaterial')
    p = N.new('ShaderNodeBsdfPrincipled')
    p.inputs['Base Color'].default_value = (0.46, 0.475, 0.50, 1)
    p.inputs['Metallic'].default_value = 1.0
    p.inputs['Roughness'].default_value = 0.2
    # fine sputter grain: a touch of roughness variation
    tc = N.new('ShaderNodeTexCoord')
    tc.object = pkg_empty
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 60.0
    nz.inputs['Detail'].default_value = 4.0
    L.new(tc.outputs['Object'], nz.inputs['Vector'])
    mr0 = N.new('ShaderNodeMapRange')
    mr0.inputs['To Min'].default_value = 0.27
    mr0.inputs['To Max'].default_value = 0.37
    L.new(nz.outputs['Fac'], mr0.inputs['Value'])
    L.new(mr0.outputs['Result'], p.inputs['Roughness'])

    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(tc.outputs['Object'], sep.inputs[0])
    dtop = math_node(N, L, 'DIVIDE', math_node(N, L, 'ADD', sep.outputs['X'], SH_X), 2 * SH_X, clamp=True)
    depth = math_node(N, L, 'DIVIDE', math_node(N, L, 'SUBTRACT', SH_TOP_Z, sep.outputs['Z']), SH_WALL_H, clamp=True)
    d = N.new('ShaderNodeMath')
    d.operation = 'MULTIPLY_ADD'
    L.new(depth, d.inputs[0])
    d.inputs[1].default_value = SH_WALL_W
    L.new(dtop, d.inputs[2])
    d = d.outputs[0]

    prog = control_value(nt, 'CTRL_progress', -0.2).outputs[0]
    glow = control_value(nt, 'CTRL_glow', 0.0).outputs[0]
    soft, band_w = 0.025, 0.06
    p_lo = math_node(N, L, 'SUBTRACT', prog, soft)
    cov = N.new('ShaderNodeMapRange')
    cov.interpolation_type = 'SMOOTHSTEP'
    L.new(d, cov.inputs['Value'])
    L.new(p_lo, cov.inputs['From Min'])
    L.new(prog, cov.inputs['From Max'])
    cov.inputs['To Min'].default_value = 1.0
    cov.inputs['To Max'].default_value = 0.0
    band = N.new('ShaderNodeMapRange')
    band.interpolation_type = 'SMOOTHSTEP'
    L.new(d, band.inputs['Value'])
    L.new(math_node(N, L, 'SUBTRACT', prog, band_w), band.inputs['From Min'])
    L.new(p_lo, band.inputs['From Max'])
    strength = math_node(N, L, 'MULTIPLY', band.outputs['Result'], glow)
    em = N.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*ACCENT_CYAN, 1)
    L.new(strength, em.inputs['Strength'])
    add = N.new('ShaderNodeAddShader')
    L.new(p.outputs['BSDF'], add.inputs[0])
    L.new(em.outputs['Emission'], add.inputs[1])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(cov.outputs['Result'], mix.inputs['Fac'])
    L.new(tr.outputs['BSDF'], mix.inputs[1])
    L.new(add.outputs['Shader'], mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])
    return mat


def add_dissolve(mat, empty):
    """Fade the material to transparent outside a soft ellipsoid around the package.

    rho = |position in the space of `empty`|: fully opaque for rho < 1, gone at rho > ISLAND_BAND.
    The empty sits on the tray; its (animated) scale is the radius of the visible island, so
    in the close-ups the machine dissolves and only the tray around the package stays."""
    nt = mat.node_tree
    N, L = nt.nodes, nt.links
    out = next(n for n in N if n.type == 'OUTPUT_MATERIAL')
    src = out.inputs['Surface'].links[0].from_socket
    tc = N.new('ShaderNodeTexCoord')
    tc.object = empty
    ln = N.new('ShaderNodeVectorMath')
    ln.operation = 'LENGTH'
    L.new(tc.outputs['Object'], ln.inputs[0])
    mr = N.new('ShaderNodeMapRange')
    mr.interpolation_type = 'SMOOTHSTEP'
    mr.inputs['From Min'].default_value = 1.0
    mr.inputs['From Max'].default_value = ISLAND_BAND
    mr.inputs['To Min'].default_value = 1.0
    mr.inputs['To Max'].default_value = 0.0
    L.new(ln.outputs['Value'], mr.inputs['Value'])
    tr = N.new('ShaderNodeBsdfTransparent')
    mix = N.new('ShaderNodeMixShader')
    L.new(mr.outputs['Result'], mix.inputs['Fac'])
    L.new(tr.outputs['BSDF'], mix.inputs[1])
    L.new(src, mix.inputs[2])
    L.new(mix.outputs[0], out.inputs['Surface'])


MACHINE_MATS = ('white', 'brushed', 'machined', 'dark', 'graphite', 'indigo', 'brass', 'screen',
                'yellow', 'red', 'lamp_green', 'lamp_amber', 'lamp_red')


def build_materials():
    M = {}
    M['white'] = mat_pbr('Powder coated white', (0.60, 0.625, 0.64), rough=0.42, spec=0.45,
                         bump=0.04, noise_scale=420.0, bump_dist=0.002)
    M['brushed'] = mat_pbr('Brushed stainless steel', (0.62, 0.635, 0.65), metal=1.0, rough=0.30,
                           rough_var=0.04, stretch=(1.0, 80.0, 80.0), noise_scale=6.0, bump=0.012,
                           bump_dist=0.002)
    M['machined'] = mat_pbr('Machined steel', (0.70, 0.72, 0.74), metal=1.0, rough=0.32,
                            rough_var=0.05, stretch=(1.0, 1.0, 30.0), noise_scale=8.0)
    M['dark'] = mat_pbr('Dark panel', (0.05, 0.06, 0.075), rough=0.42, spec=0.5)
    M['graphite'] = mat_pbr('Graphite polymer', (0.025, 0.028, 0.032), rough=0.38)
    M['indigo'] = mat_pbr('Indigo detail', (0.028, 0.07, 0.30), rough=0.32, coat=0.4)
    M['brass'] = mat_pbr('Brass', (0.86, 0.62, 0.32), metal=1.0, rough=0.28)
    M['screen'] = mat_screen('Screen glass')
    M['yellow'] = mat_pbr('Safety yellow', (0.85, 0.55, 0.06), rough=0.3, coat=0.6)
    M['red'] = mat_pbr('Signal red', (0.62, 0.025, 0.03), rough=0.3, coat=0.6)
    # stack-light lenses: green lit (machine running), amber and red off
    M['lamp_green'] = mat_pbr('Stack light green (lit)', (0.08, 0.6, 0.2), rough=0.15, coat=1.0,
                              emission=(0.25, 1.0, 0.42), emission_strength=5.0)
    M['lamp_amber'] = mat_pbr('Stack light amber', (0.55, 0.28, 0.02), rough=0.15, coat=1.0)
    M['lamp_red'] = mat_pbr('Stack light red', (0.38, 0.015, 0.02), rough=0.15, coat=1.0)
    # SiP package
    M['mold'] = mat_pbr('Mold compound', (0.008, 0.009, 0.011), rough=0.72, spec=0.22,
                        bump=0.08, noise_scale=260.0, bump_dist=0.002, rough_var=0.06)
    M['soldermask'] = mat_pbr('Solder mask', (0.008, 0.085, 0.032), rough=0.32, coat=0.7,
                              coat_rough=0.1, spec=0.5)
    M['gold'] = mat_pbr('Edge contact gold', (1.0, 0.74, 0.36), metal=1.0, rough=0.2)
    return M


MAT_BY_GLB = {
    'Powder coated white': 'white', 'Brushed stainless steel': 'brushed', 'Machined steel': 'machined',
    'Dark panel': 'dark', 'Graphite polymer': 'graphite', 'Indigo detail': 'indigo', 'Brass': 'brass',
    'Screen glass': 'screen', 'Safety yellow': 'yellow', 'Signal red': 'red', 'Mold compound': 'mold',
    'Solder mask': 'soldermask', 'Edge contact gold': 'gold',
}


def set_material(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)


# ---------------------------------------------------------------- lights
def area_light(name, loc, target, size, size_y, power, color, spread=180.0, shape='RECTANGLE',
               glossy=True, diffuse=True):
    d = bpy.data.lights.new(name, 'AREA')
    d.shape = shape
    d.size = size
    d.size_y = size_y
    d.energy = power
    d.color = color
    d.spread = math.radians(spread)
    ob = bpy.data.objects.new(name, d)
    bpy.context.scene.collection.objects.link(ob)
    ob.location = loc
    direction = Vector(target) - Vector(loc)
    ob.rotation_euler = direction.to_track_quat('-Z', 'Y').to_euler()
    ob.visible_camera = False
    ob.visible_glossy = glossy
    ob.visible_diffuse = diffuse
    return ob


def build_lights(floor, pkg_parts, tray_c):
    warm = (1.0, 0.962, 0.925)
    no_floor = bpy.data.collections.new('NotFloor')
    no_floor.objects.link(floor)
    no_floor.objects.link(tray_c)
    for co in no_floor.collection_objects:
        co.light_linking.link_state = 'EXCLUDE'
    C = (-0.2, 0.15, 0.3)      # machine centre
    L = {}
    # key: large soft box high at the front-left
    L['key'] = area_light('Key', (-6.0, -9.5, 8.0), C, 7.0, 4.5, 3200, warm, spread=110)
    # front fill from the right, low and broad, so the white cabinets keep their form
    L['fill'] = area_light('Fill', (9.0, -9.0, 1.8), C, 7.0, 3.5, 480, (0.93, 0.96, 1.0), spread=140)
    # long overhead strip: highlights along the top decks and the stainless housings
    L['top'] = area_light('TopStrip', (0.0, -2.2, 8.5), C, 12.0, 1.6, 700, (1.0, 0.99, 0.98), spread=90)
    # coloured rims from behind: cyan on the left end, violet on the right end
    L['cyan'] = area_light('RimCyan', (-4.5, 10.0, 6.5), (-2.0, 0.0, 0.6), 1.8, 7.0, 550, ACCENT_CYAN, spread=60)
    L['violet'] = area_light('RimViolet', (5.5, 10.0, 6.5), (2.4, 0.0, 0.7), 1.8, 7.0, 900, ACCENT_VIOLET, spread=60)
    # neutral top-back light for separation of the upper housings from the background
    L['back'] = area_light('Back', (0.0, 7.5, 7.0), C, 12.0, 2.0, 900, (0.96, 0.98, 1.0), spread=90)
    for key in L:
        L[key].light_linking.receiver_collection = no_floor
    # the coloured rims stay off the black mould top (it would turn lilac in the close-ups)
    no_rim = bpy.data.collections.new('NotRim')
    for ob in [floor, tray_c] + [o for o in pkg_parts if o.name.startswith('Molded SiP')]:
        no_rim.objects.link(ob)
    for co in no_rim.collection_objects:
        co.light_linking.link_state = 'EXCLUDE'
    for key in ('cyan', 'violet'):
        L[key].light_linking.receiver_collection = no_rim
    # close-up rig for the illustrated package (lights the package parts only)
    pkg = bpy.data.collections.new('PackageParts')
    for ob in pkg_parts:
        pkg.objects.link(ob)
    px, py = TRAY_XY
    pz = TRAY_TOP + 0.1
    L['pkg_key'] = area_light('PkgKey', (px - 1.4, py - 2.6, pz + 0.9), (px, py, pz - 0.03), 1.6, 0.8, 0.0, warm, spread=120)
    L['pkg_top'] = area_light('PkgTop', (px + 0.2, py + 1.6, pz + 1.9), (px, py, pz), 2.4, 0.9, 0.0, (1.0, 1.0, 1.0), spread=110)
    L['plasma'] = area_light('PlasmaGlow', (px, py - 0.2, pz + 0.9), (px, py, pz), 1.0, 0.6, 0.0, ACCENT_VIOLET,
                             spread=150, glossy=False)
    for key in ('pkg_key', 'pkg_top', 'plasma'):
        L[key].light_linking.receiver_collection = pkg
    # the shadow catcher sees only a soft overhead spot (casts the contact shadow) and an
    # unshadowed area light whose strength sets how dense that shadow can get
    only_floor = bpy.data.collections.new('OnlyFloor')
    only_floor.objects.link(floor)
    only_floor.collection_objects[0].light_linking.link_state = 'INCLUDE'
    sb = bpy.data.lights.new('ShadowSpot', 'SPOT')
    sb.energy = SHADOW_SPOT_W
    sb.shadow_soft_size = 2.2
    sb.spot_size = math.radians(85)
    sb.spot_blend = 1.0
    sbo = bpy.data.objects.new('ShadowSpot', sb)
    bpy.context.scene.collection.objects.link(sbo)
    sbo.location = (0.2, 0.2, 6.5)
    sbo.visible_camera = False
    sbo.visible_glossy = False
    sbo.light_linking.receiver_collection = only_floor
    L['shadowbox'] = sbo
    lift = area_light('FloorLift', (0.0, 0.0, 9.0), (0.0, 0.0, FLOOR_Z), 30.0, 30.0, FLOOR_LIFT, (1, 1, 1),
                      spread=180, glossy=False)
    lift.data.use_shadow = False
    lift.data.cycles.use_multiple_importance_sampling = False
    lift.light_linking.receiver_collection = only_floor
    L['floor_lift'] = lift
    # the tray catcher: a soft box right above the package + an unshadowed lift
    only_tray = bpy.data.collections.new('OnlyTray')
    only_tray.objects.link(tray_c)
    only_tray.collection_objects[0].light_linking.link_state = 'INCLUDE'
    ts = area_light('TrayShadowBox', (px - 0.25, py - 0.35, pz + 1.4), (px, py, TRAY_CATCHER_Z), 0.7, 0.7, 60.0,
                    (1, 1, 1), spread=180, glossy=False)
    ts.light_linking.receiver_collection = only_tray
    ts.light_linking.blocker_collection = pkg
    tl = area_light('TrayLift', (px, py, pz + 3.0), (px, py, TRAY_CATCHER_Z), 3.0, 3.0, 400.0, (1, 1, 1),
                    spread=180, glossy=False)
    tl.data.use_shadow = False
    tl.data.cycles.use_multiple_importance_sampling = False
    tl.light_linking.receiver_collection = only_tray
    L['tray_shadow'] = ts
    L['tray_lift'] = tl
    return L


def build_world():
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
    rmp = N.new('ShaderNodeValToRGB')
    cr = rmp.color_ramp
    cr.elements[0].position = 0.35
    cr.elements[0].color = (0.006, 0.007, 0.009, 1)
    cr.elements[1].position = 0.9
    cr.elements[1].color = (0.022, 0.025, 0.03, 1)
    mr = N.new('ShaderNodeMapRange')
    mr.inputs['From Min'].default_value = -1.0
    mr.inputs['From Max'].default_value = 1.0
    L.new(sep.outputs['Z'], mr.inputs['Value'])
    L.new(mr.outputs['Result'], rmp.inputs['Fac'])
    L.new(rmp.outputs['Color'], bg.inputs['Color'])
    bg.inputs['Strength'].default_value = 1.0
    L.new(bg.outputs['Background'], out.inputs['Surface'])


# ---------------------------------------------------------------- build
def build(variant='dark', glb=DEFAULT_GLB):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    bpy.ops.import_scene.gltf(filepath=glb)
    objs = {o.name: o for o in scene.objects}
    product, detail = objs['Product'], objs['Detail']
    M = build_materials()
    # island of the machine that stays visible in the close-ups (scale animated)
    dis = bpy.data.objects.new('DissolveIsland', None)
    scene.collection.objects.link(dis)
    dis.location = (TRAY_XY[0], TRAY_XY[1], TRAY_TOP + 0.05)
    dis.empty_display_type = 'SPHERE'
    for k in MACHINE_MATS:
        add_dissolve(M[k], dis)

    # --- illustrated package onto the tray, shield seated on the moulding
    s = PKG_SCALE
    detail.location = (TRAY_XY[0], TRAY_XY[1], TRAY_TOP + (-PKG_BOTTOM) * s + 0.0005)
    detail.scale = (s, s, s)
    pkg_parts = [o for o in detail.children if o.type == 'MESH']
    shield_parts = []
    for o in pkg_parts:
        if 'shield' in o.name.lower():
            shield_parts.append(o)
            o.location.z -= SHIELD_DROP
    # close the corner seams of the shell: the top film reaches over the side and rear walls
    top = objs['Top shield illustration']
    top.scale.x = 1.508 / 1.48
    top.scale.y = (0.918 + 0.885) / 1.77
    top.location.y = (0.918 - 0.885) / 2
    objs['Rear shield illustration'].scale.x = 1.506 / 1.48
    shield_mat = mat_shield('Deposited shield, illustration', detail)
    M['shield'] = shield_mat

    # --- materials + bevels
    for o in scene.objects:
        if o.type != 'MESH':
            continue
        glb_mat = o.data.materials[0].name if o.data.materials else ''
        in_pkg = o.parent == detail
        dims = o.dimensions
        thin = min(dims)       # mesh units (package parts: package space)
        if in_pkg:
            w = min(0.022, thin * 0.3)
        else:
            w = min(0.012, thin * 0.3)
        if o.name.startswith('LINCO branding'):
            w = 0.0
        weld_bevel(o, w)
        if 'shield' in glb_mat.lower():
            set_material(o, shield_mat)
        elif o.name.startswith('Stack light'):
            set_material(o, {'Solder mask': M['lamp_green'], 'Safety yellow': M['lamp_amber'],
                             'Signal red': M['lamp_red']}[glb_mat])
        elif glb_mat in MAT_BY_GLB:
            set_material(o, M[MAT_BY_GLB[glb_mat]])

    # --- shadow catcher
    bpy.ops.mesh.primitive_plane_add(size=80, location=(0, 0, FLOOR_Z))
    floor = bpy.context.active_object
    floor.name = 'ShadowCatcher'
    floor.is_shadow_catcher = True
    floor.visible_glossy = False
    floor.visible_diffuse = False
    floor.visible_transmission = False
    floor.visible_volume_scatter = False
    floor.data.materials.append(mat_pbr('Floor', (0.5, 0.5, 0.5), rough=0.9))

    # local catcher under the tray plate: once the machine has dissolved it carries the
    # package's contact shadow; while the plate is opaque it is hidden behind it
    bpy.ops.mesh.primitive_plane_add(size=1.0, location=(TRAY_XY[0], TRAY_XY[1], TRAY_CATCHER_Z))
    tray_c = bpy.context.active_object
    tray_c.name = 'TrayShadowCatcher'
    tray_c.scale = (1.1, 1.08, 1.0)
    tray_c.is_shadow_catcher = True
    for attr in ('visible_glossy', 'visible_diffuse', 'visible_transmission', 'visible_volume_scatter',
                 'visible_shadow'):
        setattr(tray_c, attr, False)
    tray_c.data.materials.append(floor.data.materials[0])

    lights = build_lights(floor, pkg_parts, tray_c)
    build_world()

    cam_data = bpy.data.cameras.new('Cam')
    cam_data.sensor_fit = 'HORIZONTAL'
    cam_data.sensor_width = 36.0
    cam_data.clip_start = 0.02
    cam_data.clip_end = 200
    cam = bpy.data.objects.new('Cam', cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam

    setup_render(scene, variant)
    bpy.context.view_layer.update()
    animate(scene, dict(cam=cam, mats=M, lights=lights, detail=detail, dissolve=dis))
    return scene


def setup_render(scene, variant, samples=40, res=(1600, 1200)):
    scene.render.engine = 'CYCLES'
    c = scene.cycles
    c.device = 'CPU'
    c.samples = samples
    c.use_adaptive_sampling = True
    c.adaptive_threshold = 0.015
    c.use_denoising = True
    c.denoiser = 'OPENIMAGEDENOISE'
    c.denoising_input_passes = 'RGB_ALBEDO_NORMAL'
    c.denoising_prefilter = 'ACCURATE'
    c.max_bounces = 8
    c.diffuse_bounces = 2
    c.glossy_bounces = 3
    c.transmission_bounces = 4
    c.transparent_max_bounces = 32
    c.volume_bounces = 0
    c.caustics_reflective = False
    c.caustics_refractive = False
    c.blur_glossy = 0.8
    c.sample_clamp_direct = 0.0
    c.sample_clamp_indirect = 3.0
    c.seed = 11
    c.use_animated_seed = False
    c.film_transparent_glass = True
    c.pixel_filter_type = 'BLACKMAN_HARRIS'
    c.filter_width = 1.6
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y = res
    scene.render.resolution_percentage = 100
    scene.render.use_persistent_data = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.image_settings.color_depth = '8'
    scene.render.image_settings.compression = 40
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.view_settings.exposure = -0.85
    scene.render.threads_mode = 'AUTO'
    scene.frame_start, scene.frame_end = FRAME_START, FRAME_END


# ---------------------------------------------------------------- animation
# Camera keys at the stage boundaries: (frame, azimuth, elevation, lens mm, safe margin).
# azimuth 0 = straight front (-Y); positive = camera swings toward +X (the load-station end).
# Between keys azimuth/elevation/lens are eased (zero speed at every stage boundary).
# Stage A (whole machine) and D (package) re-fit target and distance on every frame so the
# subject fills [margin, 1 - margin]. Stages B, C and E move between the fitted key views
# (distance eased in log space; the target follows the distance). Whenever the camera is so
# close that the machine would run past the frame edge, a soft radial vignette (2D, see
# VIGNETTE) fades the image out before the edge, so nothing is ever cut by the frame; the
# 3D dissolve island only removes the tray from under the package for the close-ups.
CAM_KEYS = [
    (0,  -40.0, 15.0, 50.0, 0.11),
    (21,  34.0, 19.0, 50.0, 0.11),
    (39,  24.0, 32.0, 50.0, 0.12),
    (55,  24.0, 13.0, 55.0, 0.19),
    (73, -30.0, 30.0, 55.0, 0.18),
    (95,  40.0, 22.0, 50.0, 0.125),
]
ISLAND_CENTER = (TRAY_XY[0], TRAY_XY[1], TRAY_TOP + 0.05)
PKG_CENTER = (TRAY_XY[0], TRAY_XY[1], TRAY_TOP + 0.09)
ISLAND_CLIP = 1.15     # machine points count as part of a subject up to this multiple of its radius


def cam_angles(f):
    keys = CAM_KEYS
    if f <= keys[0][0]:
        return keys[0][1:]
    for a, b in zip(keys, keys[1:]):
        if a[0] <= f <= b[0]:
            t = ramp(f, a[0], b[0])
            return tuple(lerp(x, y, t) for x, y in zip(a[1:], b[1:]))
    return keys[-1][1:]


def cam_matrix(tgt, az, el, dist):
    az_r, el_r = math.radians(az), math.radians(el)
    d = Vector((math.sin(az_r) * math.cos(el_r), -math.cos(az_r) * math.cos(el_r), math.sin(el_r)))
    loc = Vector(tgt) + d * dist
    rot = (-d).to_track_quat('-Z', 'Y')
    return loc, rot


ISLAND_R = {}   # frame -> dissolve-island radius, filled by animate()


def machine_fade(f):
    """1 = the whole machine, 0 = the package alone; eased between (the cross-dissolve weight)."""
    return 1.0 - ramp(f, *FADE_IN) + ramp(f, *FADE_OUT)


def island_cap(f):
    """Radius of the 3D dissolve island around the tray: ISLAND_FAR keeps the whole machine
    opaque, ISLAND_NEAR removes all of it so the package floats. There is no in-between on
    screen: the change happens under the 2D cross-dissolve (see FADE_IN / FADE_OUT)."""
    if ISLAND_MODE == 'far':
        return ISLAND_FAR
    if ISLAND_MODE == 'near':
        return ISLAND_NEAR
    return ISLAND_FAR if machine_fade(f) >= 0.5 else ISLAND_NEAR


def part_state(f):
    s = {}
    # coverage front of the shield film (package space units of the field d)
    s['progress'] = lerp(-0.1, SH_DMAX + 0.06, ramp(f, 58, 72))
    # cyan glow of the front: up while the film spreads, gone once it is complete
    s['glow'] = 5.0 * (ramp(f, 56, 60) - ramp(f, 69, 74))
    # violet 'plasma' wash on the package during deposition
    s['plasma'] = 22.0 * (ramp(f, 56, 61) - ramp(f, 69, 75))
    # close-up rig fades in with the push to the package and out with the pull back
    k = ramp(f, 30, 46) - ramp(f, 76, 88)
    s['pkg_key'] = 10.0 * k
    s['pkg_top'] = 9.0 * k
    # radius of the visible island around the tray (solved per frame in animate())
    s['island'] = ISLAND_R.get(f, island_cap(f))
    # contact shadow of the floating package on the tray catcher; the floor catcher is
    # lifted to white while the camera is close (its far shadows would only distract)
    near = ramp(f, 47, 55) - ramp(f, 74, 80)
    s['tray_lift'] = lerp(400.0, 18.0, near)
    s['floor_lift'] = FLOOR_LIFT * (1.0 + 40.0 * (ramp(f, 44, 52) - ramp(f, 80, 90)))
    return s


_PTS = {}


def scene_points(scene):
    """World-space vertices (numpy) of the package and of the machine; the geometry is static."""
    import numpy as np
    if _PTS:
        return _PTS['pkg'], _PTS['machine']
    dg = bpy.context.evaluated_depsgraph_get()
    pkg, mac = [], []
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.is_shadow_catcher:
            continue
        in_pkg = ob.parent is not None and ob.parent.name == 'Detail'
        ev = ob.evaluated_get(dg)
        me = ev.to_mesh()
        mw = ev.matrix_world
        vs = me.vertices
        step = max(1, len(vs) // 600)
        (pkg if in_pkg else mac).extend(tuple(mw @ vs[i].co) for i in range(0, len(vs), step))
        ev.to_mesh_clear()
    _PTS['pkg'], _PTS['machine'] = np.array(pkg), np.array(mac)
    return _PTS['pkg'], _PTS['machine']


def subject_points(scene, island, clip=ISLAND_CLIP):
    """Package + machine clipped to the dissolve island of radius `island` (points beyond
    it are pulled onto its surface, which keeps the bounds continuous in the radius)."""
    import numpy as np
    pkg, mac = scene_points(scene)
    r = island * clip
    c = np.array(ISLAND_CENTER)
    d = mac - c
    n = np.maximum(np.linalg.norm(d, axis=1), 1e-9)
    k = np.minimum(1.0, r / n)
    return np.vstack([pkg, c + d * k[:, None]])


def project(pts, loc, rot, lens, sensor, aspect):
    """Normalised frame coordinates (0..1) of world points for a horizontal-fit camera."""
    import numpy as np
    m = np.array(rot.to_matrix())          # columns: camera X, Y, Z in world space
    pc = (pts - np.array(loc)) @ m
    z = -pc[:, 2]
    k = lens / sensor
    return pc[:, 0] / z * k + 0.5, pc[:, 1] / z * k / aspect + 0.5


def fit_frame(scene, pts, tgt, az, el, lens, margin, dist=None):
    """Solve target and distance so the projected points fill [margin, 1-margin]."""
    aspect = scene.render.resolution_y / scene.render.resolution_x
    sensor = 36.0
    tgt = Vector(tgt)
    dist = dist or 12.0
    for _ in range(40):
        loc, rot = cam_matrix(tgt, az, el, dist)
        xs, ys = project(pts, loc, rot, lens, sensor, aspect)
        x0, x1, y0, y1 = xs.min(), xs.max(), ys.min(), ys.max()
        w = dist * sensor / lens
        right = rot @ Vector((1, 0, 0))
        up = rot @ Vector((0, 1, 0))
        tgt = tgt + right * ((x0 + x1) / 2 - 0.5) * w + up * ((y0 + y1) / 2 - 0.5) * w * aspect
        sc = max((x1 - x0) / (1 - 2 * margin), (y1 - y0) / (1 - 2 * margin))
        dist *= sc ** 0.8
        if abs(sc - 1) < 1e-5 and abs((x0 + x1) / 2 - 0.5) < 1e-5 and abs((y0 + y1) / 2 - 0.5) < 1e-5:
            break
    return tuple(tgt), dist


def hide_dissolved(scene):
    """Keyframe hide_render on machine parts that are entirely outside the dissolve island
    (fully transparent anyway): identical image, fewer transparent bounces, faster close-ups."""
    c = Vector(ISLAND_CENTER)
    for ob in scene.objects:
        if ob.type != 'MESH' or ob.is_shadow_catcher or (ob.parent is not None and ob.parent.name == 'Detail'):
            continue
        mw = ob.matrix_world
        ok, hit, _, _ = ob.closest_point_on_mesh(mw.inverted() @ c)
        dmin = (mw @ hit - c).length if ok else 0.0
        prev = None
        for f in range(FRAME_START, FRAME_END + 1):
            hidden = dmin > part_state(f)['island'] * ISLAND_BAND * 1.02
            if hidden != prev or f in (FRAME_START, FRAME_END):
                ob.hide_render = hidden
                ob.keyframe_insert('hide_render', frame=f)
                prev = hidden
        ob.hide_render = False
    # Cycles composites a shadow catcher seen through a (partly) transparent surface as
    # opaque black, so each catcher is only rendered while nothing dissolving lies above it:
    # the tray catcher once the tray plate is gone entirely, the floor catcher while the
    # island still holds the whole lower machine (its shadow is lifted to nothing by then).
    plate = scene.objects['Tray plate']
    ok, hit, _, _ = plate.closest_point_on_mesh(plate.matrix_world.inverted() @ c)
    d_plate = (plate.matrix_world @ hit - c).length
    for name, visible in (('TrayShadowCatcher', lambda f: part_state(f)['island'] * ISLAND_BAND * 1.02 < d_plate),
                          ('ShadowCatcher', lambda f: part_state(f)['island'] >= 1.0)):
        ob = scene.objects[name]
        prev = None
        for f in range(FRAME_START, FRAME_END + 1):
            hidden = not visible(f)
            if hidden != prev or f in (FRAME_START, FRAME_END):
                ob.hide_render = hidden
                ob.keyframe_insert('hide_render', frame=f)
                prev = hidden
        ob.hide_render = False


CAM_PATH = {}    # frame -> (target, az, el, dist, lens)
VIGNETTE = {}    # frame -> (r0, r1, r_machine): elliptical radii, 1.0 = frame mid-edges
VIG_R0, VIG_FEATHER, VIG_OFF = 0.76, 0.32, 2.6
VIG_OPEN_BELOW, VIG_CLOSE_AT = 0.93, 1.2   # machine extent (same metric) at which it opens / closes


def vignette(f):
    """(r0, r1) of the radial alpha falloff for frame f: alpha 1 inside r0, 0 beyond r1, with
    r = sqrt(((x - 0.5) / 0.5)^2 + ((y - 0.5) / 0.5)^2) in normalised frame coordinates."""
    v = VIGNETTE.get(f) if VIG_ENABLED else None
    return (v[0], v[1]) if v else (VIG_OFF, VIG_OFF + VIG_FEATHER)
def solve_camera(scene):
    """Camera path (see the note above CAM_KEYS), dissolve-island radius and 2D vignette per frame."""
    CAM_PATH.clear()
    ISLAND_R.clear()
    aspect = scene.render.resolution_y / scene.render.resolution_x
    keys = {k[0]: k for k in CAM_KEYS}
    # fitted key views
    kfit = {}
    kfit[39] = fit_frame(scene, subject_points(scene, ISLAND_MID), (2.3, 0.2, 0.5), *keys[39][1:4], keys[39][4])
    kfit[95] = fit_frame(scene, subject_points(scene, ISLAND_FAR), (-0.2, 0.15, 0.4), *keys[95][1:4], keys[95][4])
    # stage A: whole machine, refit every frame
    tgt, dist = (-0.2, 0.15, 0.4), None
    for f in range(0, 22):
        az, el, lens, margin = cam_angles(f)
        tgt, dist = fit_frame(scene, subject_points(scene, ISLAND_FAR), tgt, az, el, lens, margin, dist)
        CAM_PATH[f] = (tgt, az, el, dist, lens)
    kfit[21] = CAM_PATH[21][0], CAM_PATH[21][3]
    # stage D: package only, refit every frame
    pkg_only = subject_points(scene, 1e-4, 1.0)
    tgt, dist = PKG_CENTER, None
    for f in range(55, 74):
        az, el, lens, margin = cam_angles(f)
        tgt, dist = fit_frame(scene, pkg_only, tgt, az, el, lens, margin, dist)
        CAM_PATH[f] = (tgt, az, el, dist, lens)
    kfit[55] = CAM_PATH[55][0], CAM_PATH[55][3]
    kfit[73] = CAM_PATH[73][0], CAM_PATH[73][3]
    # stages B, C, E: eased moves between the key views
    for a, b in ((21, 39), (39, 55), (73, 95)):
        (ta, da), (tb, db) = kfit[a], kfit[b]
        for f in range(a, b + 1):
            if f in CAM_PATH and f not in (39, 95):
                continue
            t = ramp(f, a, b)
            az, el, lens, _ = cam_angles(f)
            dist = math.exp(lerp(math.log(da), math.log(db), t))
            # the target moves in step with the distance (not with t): while the camera is
            # still close the target stays near the close subject, so nothing is pushed
            # out of the frame during a big zoom
            tt = (dist - da) / (db - da) if abs(db - da) > 1e-9 else t
            tgt = tuple(lerp(x, y, tt) for x, y in zip(ta, tb))
            CAM_PATH[f] = (tgt, az, el, dist, lens)
    for f in range(FRAME_START, FRAME_END + 1):
        ISLAND_R[f] = island_cap(f)
    # 2D vignette: while the camera is so close that the machine would run out of the
    # frame, the image fades out radially (applied by render_seq.py after rendering)
    import numpy as np
    pkg, mac = scene_points(scene)
    dc = np.linalg.norm(mac - np.array(ISLAND_CENTER), axis=1)
    VIGNETTE.clear()
    for f in range(FRAME_START, FRAME_END + 1):
        # only what the dissolve island leaves visible counts
        pts = np.vstack([pkg, mac[dc < ISLAND_R[f] * ISLAND_BAND]])
        tgt, az, el, dist, lens = CAM_PATH[f]
        loc, rot = cam_matrix(tgt, az, el, dist)
        m = np.array(rot.to_matrix())
        pc = (pts - np.array(loc)) @ m
        if (pc[:, 2] > -0.05).any():
            r_mach = 99.0
        else:
            xs, ys = project(pts, loc, rot, lens, 36.0, aspect)
            r_mach = float(np.sqrt(((xs - 0.5) / 0.5) ** 2 + ((ys - 0.5) / 0.5) ** 2).max())
        t = smootherstep((VIG_CLOSE_AT - r_mach) / (VIG_CLOSE_AT - VIG_OPEN_BELOW))
        VIGNETTE[f] = (lerp(VIG_R0, VIG_OFF, t), r_mach)
    # smooth in time; never looser than required on any frame (so it only opens more slowly)
    raw = {f: v[0] for f, v in VIGNETTE.items()}
    sm = dict(raw)
    for _ in range(3):
        sm = {f: (0.25 * sm.get(f - 1, sm[f]) + 0.5 * sm[f] + 0.25 * sm.get(f + 1, sm[f])) for f in sm}
    for f, (r0, rm) in list(VIGNETTE.items()):
        r0 = min(sm[f], raw[f])
        VIGNETTE[f] = (round(r0, 4), round(r0 + VIG_FEATHER, 4), round(rm, 3))


def animate(scene, R):
    cam = R['cam']
    cam.rotation_mode = 'QUATERNION'
    sh = R['mats']['shield'].node_tree.nodes
    n_prog, n_glow = sh['CTRL_progress'].outputs[0], sh['CTRL_glow'].outputs[0]
    Ls = R['lights']
    solve_camera(scene)
    for f in range(FRAME_START, FRAME_END + 1):
        s = part_state(f)
        n_prog.default_value = s['progress']
        n_prog.keyframe_insert('default_value', frame=f)
        n_glow.default_value = s['glow']
        n_glow.keyframe_insert('default_value', frame=f)
        R['dissolve'].scale = tuple(s['island'] * k for k in ISLAND_SHAPE)
        R['dissolve'].keyframe_insert('scale', frame=f)
        for key in ('plasma', 'pkg_key', 'pkg_top', 'tray_lift', 'floor_lift'):
            Ls[key].data.energy = s[key]
            Ls[key].data.keyframe_insert('energy', frame=f)
    _linearize([R['mats']['shield'].node_tree, R['dissolve']] +
               [Ls[k].data for k in ('plasma', 'pkg_key', 'pkg_top', 'tray_lift', 'floor_lift')])
    hide_dissolved(scene)
    for f in range(FRAME_START, FRAME_END + 1):
        tgt, az, el, dist, lens = CAM_PATH[f]
        loc, rot = cam_matrix(tgt, az, el, dist)
        cam.location = loc
        cam.rotation_quaternion = rot
        cam.data.lens = lens
        cam.keyframe_insert('location', frame=f)
        cam.keyframe_insert('rotation_quaternion', frame=f)
        cam.data.keyframe_insert('lens', frame=f)
    _linearize([cam, cam.data])
    scene.frame_set(FRAME_START)


def _linearize(idbs):
    for idb in idbs:
        ad = idb.animation_data
        if ad and ad.action:
            for fc in _fcurves(ad):
                for kp in fc.keyframe_points:
                    kp.interpolation = 'LINEAR'


def _fcurves(ad):
    act = ad.action
    if hasattr(act, 'fcurves'):
        try:
            return list(act.fcurves)
        except Exception:
            pass
    out = []
    for layer in getattr(act, 'layers', []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                out.extend(cb.fcurves)
    return out


# ---------------------------------------------------------------- framing check
def framing_report(scene, frames=None):
    """Per frame: island radius, vignette and the bounds of everything that is more than
    half visible (inside the island and inside the vignette midpoint), from the keyed camera."""
    import numpy as np
    rows = []
    frames = frames if frames is not None else range(FRAME_START, FRAME_END + 1)
    aspect = scene.render.resolution_y / scene.render.resolution_x
    cam = scene.camera
    pkg, mac = scene_points(scene)
    c = np.array(ISLAND_CENTER)
    for f in frames:
        scene.frame_set(f)
        loc, rot = cam.matrix_world.to_translation(), cam.matrix_world.to_quaternion()
        isl = part_state(f)['island']
        keep = np.linalg.norm(mac - c, axis=1) < isl * (1 + 0.5 * (ISLAND_BAND - 1))
        pts = np.vstack([pkg, mac[keep]])
        m = np.array(rot.to_matrix())
        pts = pts[((pts - np.array(loc)) @ m)[:, 2] < -0.01]
        xs, ys = project(pts, loc, rot, cam.data.lens, 36.0, aspect)
        r0, r1 = vignette(f)
        r = np.sqrt(((xs - 0.5) / 0.5) ** 2 + ((ys - 0.5) / 0.5) ** 2)
        vis = r < 0.5 * (r0 + r1)
        xs, ys = xs[vis], ys[vis]
        rows.append((f, isl, r0, r1, VIGNETTE.get(f, (0, 0, 0))[2], (xs.min(), xs.max(), ys.min(), ys.max())))
    return rows


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('--variant', default='dark', choices=['dark', 'light'])
    ap.add_argument('--glb', default=DEFAULT_GLB)
    ap.add_argument('--save', default=os.path.join(HERE, 'corona_seq.blend'))
    ap.add_argument('--check-framing', action='store_true')
    a = ap.parse_args(argv)
    scene = build(a.variant, a.glb)
    if a.check_framing:
        for f, isl, r0, r1, rm, (x0, x1, y0, y1) in framing_report(scene):
            flag = '' if (x0 >= 0.099 and x1 <= 0.901 and y0 >= 0.099 and y1 <= 0.901) else '  <-- outside 80% safe area'
            print('frame %3d  island %5.2f  vignette %.2f..%.2f (machine r %6.2f)  visible x %.3f..%.3f y %.3f..%.3f%s'
                  % (f, isl, r0, r1, min(rm, 99), x0, x1, y0, y1, flag))
    if a.save:
        bpy.ops.wm.save_as_mainfile(filepath=a.save)
        print('saved', a.save)


if __name__ == '__main__':
    main(sys.argv[1:])
