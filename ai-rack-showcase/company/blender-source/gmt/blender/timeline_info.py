"""Frame labels for contact sheets without importing bpy (mirrors scene.STAGES / TIMELINE)."""
import ast
import os

_src = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'scene.py'), encoding='utf-8').read()
_tree = ast.parse(_src)
_vals = {}
for node in _tree.body:
    if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name) and node.targets[0].id in ('STAGES', 'TIMELINE', 'MIDPOINTS', 'PEAKS'):
        _vals[node.targets[0].id] = ast.literal_eval(node.value)
STAGES, TIMELINE = _vals['STAGES'], _vals['TIMELINE']
MIDPOINTS, PEAKS = _vals['MIDPOINTS'], _vals['PEAKS']


def label(f):
    st = [s for s in STAGES if s[1] <= f <= s[2]]
    shots = [s for s, a, b in TIMELINE if a <= f <= b]
    tag = ''
    if st and st[0][3] == f:
        tag = ' KEY'
    if f in MIDPOINTS:
        tag += ' MID'
    elif len(shots) > 1:
        tag += ' diss'
    return '%s %s%s' % (st[0][0] if st else '?', '+'.join(shots), tag)
