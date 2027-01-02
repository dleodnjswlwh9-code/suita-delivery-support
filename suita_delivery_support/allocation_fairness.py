"""Additional delivery constraint, applied to each cumulative round end."""
import math
REV32='rev32'
TARGET_FIRST='target_first'

def policy(value=TARGET_FIRST):
    if value != TARGET_FIRST:
        raise ValueError('目標達成優先の新モデルです。画面を再読み込みして初めから計算してください。')
    return TARGET_FIRST

def quota_for_state(targets,demand,received=None,min_visit=None):
    # Minimum visit quantity is an independent constraint, never raises quota.
    return [max(0,math.ceil(float(a)*int(d)-1e-10)) for a,d in zip(targets,demand)]

def allowed(cumulative,quotas,received):
    return (all(c<=max(q,r)+1e-7 for c,q,r in zip(cumulative,quotas,received))
            or all(c>=q-1e-7 for c,q in zip(cumulative,quotas)))

def quotas(rows):
    return quota_for_state([r['targetRate'] for r in rows],[r['demand'] for r in rows])

def gaps(rows):
    return [max(0,q-r['stock']) for q,r in zip(quotas(rows),rows)]

def terminal_bounds(lo,hi,gap,budget):
    """Union of two feasible boxes: no new excess OR all quotas met."""
    capped=[min(h,g) for h,g in zip(hi,gap)]
    fulfilled=[max(l,g) for l,g in zip(lo,gap)]
    for lower,upper in ((list(lo),capped),(fulfilled,list(hi))):
        if all(l<=h for l,h in zip(lower,upper)) and sum(lower)<=budget+1e-7:
            yield list(zip(lower,upper))

def terminal_lp(c,A,b,lo,hi,gap,budget,tie_obj):
    from scipy.optimize import linprog
    results=[]
    for bounds in terminal_bounds(lo,hi,gap,budget):
        bounds=bounds+[(None,None)]
        ans=linprog(c,A_ub=A,b_ub=b,bounds=bounds,method='highs')
        if ans.success:
            tie=linprog(tie_obj,A_ub=A,b_ub=b,A_eq=[c],b_eq=[ans.fun],bounds=bounds,method='highs')
            if tie.success:results.append((float(ans.fun),float(tie.x[-1]),tie))
    if not results:raise ValueError('目標達成優先・最小配送量・必須訪問・在庫条件を同時に満たせません。条件を確認してください。')
    return min(results,key=lambda r:r[:2])[2]

def append_limits(add,columns,gap,upper,met):
    """columns[i][r] holds quantity-variable indices for shelter i, round r.
    z_r=1 -> all quota gaps filled; z_r=0 -> at most each gap.
    """
    for r,z in enumerate(met):
        for i,g in enumerate(gap):
            ids=[j for wave in columns[i][:r+1] for j in wave]
            add([(j,1) for j in ids]+[(z,-g)],l=0)
            add([(j,1) for j in ids]+[(z,-max(0,upper[i]-g))],h=g)

def add_model_limits(model,columns,gap,upper,budget,integer=True):
    R=len(columns[0])
    if not any(gap):return
    restricted=sum(gap)>budget or any(g>h for g,h in zip(gap,upper))
    met=model.var((R,),hi=0 if restricted else 1,integer=integer)
    def add(terms,l=-math.inf,h=math.inf):
        model.row([t[0] for t in terms],[t[1] for t in terms],lo=l,hi=h)
    append_limits(add,columns,gap,upper,met)

def waves_ok(rows,waves):
    initial=[r['stock'] for r in rows];q=quotas(rows);cum=initial.copy()
    for wave in waves:
        for i,v in wave.items():cum[i]+=v
        if not allowed(cum,q,initial):return False
    return True

def assignment_ok(rows,assignments,R):
    waves=[{} for _ in range(R)]
    for a in assignments:
        wave=waves[a['round']-1]
        for v in a['visits']:
            i=v['index'];wave[i]=wave.get(i,0)+v['kits']
    return waves_ok(rows,waves)
