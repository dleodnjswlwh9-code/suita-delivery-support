"""Rev32 plan selection, shared across the exact example and city candidates.

Source: plan_rolling_stage.m (default extraMinutes=Inf), rolling_cases/rolling_choose.m.
No allocation constraint, F1, F2 or F3 is modified.
"""
import math

DEFAULT_PRIORITY = 'urgency'
PRIORITIES = ('time', 'urgency', 'balance', 'balanced')

def choose_plan(front, priority=DEFAULT_PRIORITY, *, time_key='f2', shortage_key='f3'):
    if priority not in PRIORITIES:
        raise ValueError('配送計画の優先基準を確認してください')
    if not front:
        raise ValueError('配送候補が見つかりませんでした')
    times = [float(p[time_key]) for p in front]
    gaps = [float(p[shortage_key]) for p in front]
    if not all(math.isfinite(v) for v in times + gaps):
        raise ValueError('配送評価値が不正です')
    if priority == 'time':
        cols = [times, gaps]
    elif priority == 'urgency':
        cols = [gaps, times]
    else:
        def scaled(x):
            lo, hi = min(x), max(x)
            return [(v-lo)/(hi-lo) if hi-lo > 1e-12*max(1,abs(hi)) else 0 for v in x]
        scores = [(x+y)*.5 for x,y in zip(scaled(times),scaled(gaps))]
        cols = [scores, times, gaps]
    # Equivalent to rolling_choose.m lexPick, including its scale-aware tolerance.
    tol = 1e-9*max(1,max(abs(v) for col in cols for v in col))
    ids = list(range(len(front)))
    for values in cols:
        best = min(values[i] for i in ids)
        ids = [i for i in ids if values[i] <= best+tol]
    return front[ids[0]]
