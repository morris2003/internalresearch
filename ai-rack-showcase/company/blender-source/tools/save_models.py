"""Save every shot of a company hero as a .blend file (the models, materials, lights and camera Blender builds from
the scene code), posed at its bake frame, so the scenes can be opened and inspected in the Blender app.

    blender -b --factory-startup --python ../../tools/save_models.py -- [--out ../models] [--only a,b]

Run it in blender-source/<company>/blender/ (like export_rt.py; for lincotech and membrane the adapter rt_scene.py is
used as the scene module, as their export_rt.py does). One file per shot: <out>/<shot>.blend (the shot's own
collection, camera and light rig; the other shots are not in it). The bake frame comes from export_rt.py's CONFIG
['light']['frames'] (default: the middle of the shot). Textures the scene loads (membrane's Qflow label) are packed
into the file.
"""
import argparse
import importlib.util
import math
import os
import sys
import time


def main(argv):
    here = os.getcwd()
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', default=os.path.join(here, '..', 'models'))
    ap.add_argument('--only', default='')
    a = ap.parse_args(argv)
    sys.path.insert(0, here)
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import bpy
    # the scene module the exporter uses (rt_scene.py adapters where present)
    if os.path.isfile(os.path.join(here, 'rt_scene.py')):
        spec = importlib.util.spec_from_file_location('rt_scene', os.path.join(here, 'rt_scene.py'))
        Q = importlib.util.module_from_spec(spec)
        sys.modules['scene_adapter'] = Q
        spec.loader.exec_module(Q)
        sys.modules['scene'] = Q
    else:
        import scene as Q
    spec = importlib.util.spec_from_file_location('export_cfg', os.path.join(here, 'export_rt.py'))
    E = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(E)
    frames = (getattr(E, 'CONFIG', {}).get('light') or {}).get('frames', {})
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    only = set(x for x in a.only.split(',') if x)
    for shot, s0, s1 in Q.TIMELINE:
        if only and shot not in only:
            continue
        t0 = time.time()
        f = float(frames.get(shot, (s0 + s1) / 2.0))
        S = Q.Scene([shot])
        S.activate(shot, int(math.floor(f)))
        sh = S.shots[shot]
        bpy.context.scene.frame_current = int(math.floor(f))
        sh.apply(f if abs(f - round(f)) > 1e-9 else int(round(f)))
        bpy.context.view_layer.update()
        bpy.context.scene.camera = sh.cam
        try:
            bpy.ops.file.pack_all()
        except Exception:  # noqa: nothing to pack
            pass
        path = os.path.join(out, '%s.blend' % shot)
        bpy.context.preferences.filepaths.save_version = 0     # no <shot>.blend1 backup next to it
        bpy.ops.wm.save_as_mainfile(filepath=path, compress=True, copy=True)
        print('[save_models] %s (frame %g): %s, %.1f MB, %.1fs' % (shot, f, path, os.path.getsize(path) / 1e6,
                                                                time.time() - t0), flush=True)


if __name__ == '__main__':
    main(sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else [])
