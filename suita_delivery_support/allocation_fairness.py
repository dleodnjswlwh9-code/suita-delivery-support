"""Optional target-first feasible-region extension; original Rev32 is unchanged."""
import math
REV32='rev32'
TARGET_FIRST='target_first'
POLICIES=(REV32,TARGET_FIRST)

def policy(value):
    if value not in POLICIES:raise ValueError('配分方針を確認してください。')
    return value

def quota_for_state(targets,demand,received,min_visit):
    """Smallest indivisible quantity reaching the target, including valid min-lot/mandatory visits.

    An existing surplus is immutable; this never recalls previously delivered stock.
    """
    quotas=[]
    for a,d,r in zip(targets,demand,received):
        q=math.ceil(a*d-1e-10)
        if d-r>=min_visit and (0<q-r<min_visit or r==0):
            q=max(q,r+min_visit)
        quotas.append(min(int(d),q))
    return quotas

def allowed(cumulative,quotas,received):
    return all(c<=max(q,r) for c,q,r in zip(cumulative,quotas,received)) or all(c>=q for c,q in zip(cumulative,quotas))
