"""S4 wafer flip timing (review 3 #1), pure python (no bpy): used by stages/s4_grind.py, qa.py --flip and
tests/flip_clearance.py.

The taped wafer stack (tape radius 1.52) rises, turns 180 deg about a HORIZONTAL axis that lies along
the grind camera's view direction (world Y turned by the shot az), then sets down tape side down:

    rise      69.2-71.0  to +1.75 (smootherstep; review 3 asked 69.8-71.0, which put the whole rise between
                         the rendered frames 70 and 71: 0.06 -> 1.75; from 69.2 the steps are 0.72 / 1.03)
    turn      70.6-73.6  linear trapezoid (acc 0): rendered steps 24 / 60 / 60 / 36 deg, never > 60
    set down  73.2-75.0  (smootherstep; review 3 asked 73.2-74.4: 1.38 / 0.37, now 0.72 / 1.03)

Mid-turn (frame 72, 84 deg) the wafer is seen edge-on: the camera's view vector lies in the plane
the wafer normal turns away from, so n.v = -cos(theta) sin(el) (0.06 at 72: a thin line).
Hard rule (tests): while the stack is tilted, lift >= 1.52 |sin theta| + 0.08 at every sub-frame, so the
lowest rim point stays >= 0.08 above the chuck top.
"""
import math

RISE = (69.2, 71.0)
TURN = (70.6, 73.6)
DOWN = (73.2, 75.0)
LIFT = 1.75
R_STACK = 1.52
CLEAR = 0.08
TURN_ACC = 0.0           # C.trap acc: 3 frames for 180 deg; any easing makes a rendered step > 60 deg


def _clamp01(t):
    return max(0.0, min(1.0, t))


def _smootherstep(t):
    t = _clamp01(t)
    return t * t * t * (t * (t * 6 - 15) + 10)


def _lin(f, a, b):
    return _clamp01((f - a) / (b - a))


def _trap(f, a, b, acc):
    """Same as lib.common.trap."""
    t = _clamp01((f - a) / (b - a))
    v = 1.0 / (1.0 - acc)
    if acc > 0 and t < acc:
        return v * t * t / (2 * acc)
    if acc > 0 and t > 1 - acc:
        return 1.0 - v * (1 - t) * (1 - t) / (2 * acc)
    return v * (t - acc / 2)


def lift(f):
    """Height of the stack pivot above its rest position."""
    return LIFT * _smootherstep(_lin(f, *RISE)) * (1.0 - _smootherstep(_lin(f, *DOWN)))


def theta(f):
    """Turn angle (rad), 0 = tape on top (pre-flip), pi = tape down."""
    return math.pi * _clamp01(_trap(f, TURN[0], TURN[1], TURN_ACC))


def check(f0=69.0, f1=75.0, step=0.1, verbose=False):
    """Flip clearance + step test. Returns a list of failure strings (empty = pass)."""
    bad = []
    n = int(round((f1 - f0) / step))
    for i in range(n + 1):
        f = f0 + i * step
        th = theta(f)
        s = abs(math.sin(th))
        if s > 1e-9:
            need = R_STACK * s + CLEAR
            if lift(f) < need - 1e-9:
                bad.append('f%.1f lift %.3f < %.3f (theta %.1f deg)' % (f, lift(f), need, math.degrees(th)))
        if verbose:
            print('f%.1f  theta %6.1f  lift %.3f  need %.3f' % (f, math.degrees(th), lift(f), R_STACK * s + CLEAR if s > 1e-9 else 0.0))
    for k in range(int(f0), int(f1)):
        d = math.degrees(abs(theta(k + 1) - theta(k)))
        if d > 60.0 + 1e-6:
            bad.append('step %d->%d %.1f deg > 60' % (k, k + 1, d))
    return bad


if __name__ == '__main__':
    import sys
    b = check(verbose='-v' in sys.argv)
    for k in range(69, 76):
        print('frame %d  theta %5.1f deg  lift %.3f' % (k, math.degrees(theta(k)), lift(k)))
    print('flip clearance: %s' % ('PASS' if not b else 'FAIL\n  ' + '\n  '.join(b)))
    sys.exit(1 if b else 0)
