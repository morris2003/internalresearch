"""Stage 4 'clean' view: the cut-away line without the clutter in front of / below / above the
plasma-clean chamber, plus a softer, more visible blue glow over the tray.

It is the 'cut' view with some objects hidden and the clean-plasma glow raised, rendered with
the same camera; scene.DISSOLVES fades cut -> clean while the camera pushes in (64-69) and
clean -> cut while it eases back to the frozen frame-77 pose (73-78), so frame 78 (rendered
from the frozen snapshot) follows on exactly. Nothing here is shared with frames >= 78: hidden
objects are reset to visible and the shared glow material and light are set to their 'cut'
values whenever another view is applied; the extra haze lives in its own collection CLEAN_FX.
"""
import bpy

import common as cm
import line as ln

# below the deck (pumps, cabinet frame, return conveyor) and the services on top
HIDE_PREFIX = ('cab_post', 'cab_base', 'cab_back', 'cab_deck', 'foot', 'ret_', 'svc_pipe', 'cable_tray', 'clean_match',
               'clean_rf', 'lm_foot', 'em_foot')
HIDE_SUFFIX = ('_neck', '_pflange', '_pump', '_pcap', '_fore', '_act', '_lid', '_conn', '_conn2', '_topflange',
               '_topcap')
GLOW_BOOST = 1.7
LIGHT_BOOST = 2.2


class Clean:
    pass


def _clutter():
    obs = []
    for ob in bpy.data.objects:
        n = ob.name.split('.')[0]
        if n.startswith(HIDE_PREFIX) or n.endswith(HIDE_SUFFIX) or '_wl' in n:
            if any(c.name in ('LINE_COMMON', 'LINE_INTERIOR') for c in ob.users_collection):
                obs.append(ob)
    return obs


def build(line):
    c = Clean()
    coll = cm.collection('CLEAN_FX')
    c.hidden = _clutter()
    # section faces: a calmer mid grey in this view (swapped on the mesh, restored for other views)
    c.cut_obs = [ob for ob in bpy.data.objects if ob.type == 'MESH' and len(ob.data.materials)
                 and ob.data.materials[0] == line.M['cut']]
    c.cut_dark = cm.mat_pbr('Section face (clean view)', (0.19, 0.2, 0.215), rough=0.6)
    x = ln.XS[1]
    c.haze_m = cm.mat_emit('Clean haze', (0.30, 0.56, 1.0), 1.6, fade_edges=0.5, alpha=0.3)
    c.haze = ln.ellipsoid('clean_haze', (0.5, 0.31, 0.07), (x, 0.0, ln.TAPE_TOP + 0.075), c.haze_m, coll)
    c.haze.visible_shadow = False
    return c


def apply(c, line, f, view):
    """Call after line.animate() for every line view (ext / cut / clean)."""
    on = view == 'clean'
    for ob in c.hidden:
        ob.hide_render = on
    for ob in c.cut_obs:
        ob.data.materials[0] = c.cut_dark if on else line.M['cut']
    if on:
        lvl = line.M['clean_glow'].node_tree.nodes['CTRL_level'].outputs[0].default_value
        cm.set_ctrl(line.M['clean_glow'], 'CTRL_level', lvl * GLOW_BOOST)
        line.lights_proc['clean'].data.energy *= LIGHT_BOOST
        cm.set_ctrl(c.haze_m, 'CTRL_level', lvl)
