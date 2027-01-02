"""Shared Rev32 scoring and representative selection; no optimality claims.
Source: plan_metrics.m, pareto_front.m, select_representative.m (Rev32).
"""
def target(row, default):
    return float(row.get('targetRate', default))

def weight(row, default):
    return 1/(1-target(row, default))

def shortage(row, qty, default):
    return weight(row,default)*max(0., target(row,default)-(row['stock']+qty)/row['demand'])

def evaluate(rows, rounds, events, elapsed, travel, a, minimum, h=1, route_key=()):
    active=[i for i,row in enumerate(rows) if row['remaining']>=minimum and row['demand']>0]
    cum=[0]*len(rows); maxima=[]; sums=[]
    for r,quantities in enumerate(rounds):
        cum=[v+q for v,q in zip(cum,quantities)]
        if r<len(rounds)-1:
            v=[rows[i]['urgency']*shortage(rows[i],cum[i],a) for i in active]
            maxima.append(max(v,default=0.));sums.append(sum(v))
    U=sum(shortage(rows[i],cum[i],a) for i in active)
    cum=[0]*len(rows);D=0.;last=0.
    def gap():return sum(rows[i]['urgency']*shortage(rows[i],cum[i],a) for i in active)
    for now,i,q in sorted(events):
        D+=(now-last)*gap();cum[i]+=q;last=now
    D+=(elapsed-last)*gap()
    rot=[(h-1+i)%len(rows) for i in range(len(rows))]
    tie=(tuple(-rounds[0][i] for i in rot),tuple(route_key),tuple(-q for r in rounds[1:] for q in r))
    return dict(f3=sum(maxima)+len(rounds)*U,f3s=sum(sums),travel=travel,D=D,rotationKey=tie,roundMax=maxima,terminal=U)

def representative_key(q):
    return (round(q['f3s'],8),round(q['travel'],8),round(q['D'],8),q['rotationKey'])

def epsilon_front(candidates):
    """Exact epsilon sweep of the supplied finite pool ONLY, not of all routes."""
    pool=list(candidates);front=[]
    while pool:
        best=min(pool,key=lambda q:(round(q['f3'],8),round(q['f2'],8),representative_key(q)))
        front.append(best)
        pool=[q for q in pool if q['f2']<best['f2']-1e-8]
    return list(reversed(front))
