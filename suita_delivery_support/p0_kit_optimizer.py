"""Reduced two-depot integer-kit P0 MILP and incumbent improvement.

The model optimizes per-shelter quantities, truck assignments and delivery
rounds. It enforces per-hub stocks, loading concurrency and conservative
20-km/h round-trip time upper bounds, NOT exact road-network route arcs or
closures. Its certified status is not proof for the full road routing problem.
"""
from __future__ import annotations
from rev32_metrics import target as aspiration, weight
import math
import json
import hashlib
import copy
import numpy as np
from scipy.optimize import milp, Bounds, LinearConstraint
from scipy.sparse import coo_matrix
from kit_planning import (clean_input, solve_p1, f1_score, KitInputError,
                          TRUCK_CAP_KITS, KIT_KG)

MAX_ASSIGNMENT_CELLS = 12500
P0_MODEL_NAME = 'basic-pooled-integer-kit-p0'
P0_ALGORITHM_REVISION = 84


def p0_problem_signature(payload, *, clean=None):
    """Canonical full P0 problem and solver settings; excludes P2 Δ/road mode.

    Supports reusing only a P0 answer for the *identical* shelter, fleet,
    inventory, target, time-limit and solver-tolerance snapshot. The checksum
    is a cache key, not a cryptographic proof that a client result is valid.
    """
    c=clean if clean is not None else clean_input(payload)
    relevant={k:c[k] for k in ('a','rho','available','trucks','rounds','delta',
        'rows','fleet','hubStockKits','vehicleHubCounts','maxRoundMinutes',
        'maxTotalMinutes','loadingParallel','stopWorkMinutes','visitWindows')}
    relevant['rows']=[{k:v for k,v in row.items() if k!='urgency'} for row in c['rows']]
    relevant['p0AlgorithmRevision']=P0_ALGORITHM_REVISION
    relevant['p0TimeLimitSec']=float((payload or {}).get('p0TimeLimitSec',60))
    relevant['p0MipGapPercent']=float((payload or {}).get('p0MipGapPercent',0.2))
    relevant['p0MinimumKg']=float((payload or {}).get('p0MinimumKg',c['delta']*KIT_KG))
    raw=json.dumps(relevant,sort_keys=True,separators=(',',':'),ensure_ascii=False,allow_nan=False)
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _refine_p0_incumbent(c, result, *, max_moves=40, max_evaluations=16000):
    """Improve the P0 incumbent without altering ANY fixed external controls.

    A kit transfer between two visited shelters ON THE SAME truck and round
    keeps visit flags, total vehicle loading, per-hub stock, round loading waves,
    conservative travel-time terms and aggregated unloading duration unchanged.
    In the presence of individual visit windows, do not use this shortcut.
    The reduced P0 MILP still owns the global search and optimality bounds.
    """
    if (not result.get('feasible') or not result.get('assignment')
            or c.get('visitWindows')):
        return result
    assignments=copy.deepcopy(result['assignment'])
    allocations=list(result['plannedAdditions'])
    rows=c['rows'];delta=c['delta'];a=c['a'];rho=c['rho']
    original_f1=float(result['f1Feasible']);initial_eta=float(result['etaUpperBound'])
    f1=original_f1;steps=0;checks=0
    while steps<max_moves and checks<max_evaluations:
        best=None;best_f1=f1
        for ai,ass in enumerate(assignments):
            visits=ass['visits']
            if len(visits)<2:continue
            for si,from_v in enumerate(visits):
                src=from_v['index'];surplus=from_v['kits']-delta
                if surplus<1:continue
                for di,to_v in enumerate(visits):
                    if di==si:continue
                    dst=to_v['index'];room=rows[dst]['remaining']-allocations[dst]
                    movable=min(surplus,room)
                    if movable<1:continue
                    # Include the smallest integer change and the full possible
                    # transfer, since max-deficit and rho terms have kinks.
                    choices={1,movable,2,3,5,10,20,50,100,movable//2}
                    for amount in choices:
                        if not 1<=amount<=movable:continue
                        checks+=1
                        trial=allocations.copy();trial[src]-=amount;trial[dst]+=amount
                        score=float(f1_score(rows,trial,a,rho,delta))
                        if score<best_f1-1e-10:
                            best=(ai,si,di,amount,src,dst)
                            best_f1=score
                        if checks>=max_evaluations:break
                    if checks>=max_evaluations:break
                if checks>=max_evaluations:break
            if checks>=max_evaluations:break
        if best is None:break
        ai,si,di,amount,src,dst=best
        assignments[ai]['visits'][si]['kits']-=amount
        assignments[ai]['visits'][di]['kits']+=amount
        allocations[src]-=amount;allocations[dst]+=amount
        f1=best_f1;steps+=1
    if not steps:return dict(result,refinementMoves=0,refinementEvaluations=checks,
                             etaBeforeRefinement=initial_eta,etaImprovement=0.)
    # Independent conservation and vehicle/round checks after changing the
    # integer plan. No changed hub, vehicle, or delivery round is allowed.
    for before,after in zip(result['assignment'],assignments):
        if (before['truck']!=after['truck'] or before['round']!=after['round']
                or before['loadKits']!=sum(v['kits'] for v in after['visits'])
                or any(v['kits']<delta for v in after['visits'])):
            raise KitInputError('P0改善候補の車両・配送量検証に失敗しました。')
    if (sum(allocations)!=sum(result['plannedAdditions'])
            or any(q<0 or q>r['remaining'] for q,r in zip(allocations,rows))):
        raise KitInputError('P0改善候補の需要・物資量検証に失敗しました。')
    improved=max(0.,float(f1-result['f1Star']))
    result=dict(result,assignment=assignments,plannedAdditions=allocations,
        f1Feasible=float(f1),etaUpperBound=improved,
        refinementMoves=steps,refinementEvaluations=checks,
        etaBeforeRefinement=initial_eta,etaImprovement=initial_eta-improved,
        reason=(result.get('reason') or '')+' 同一車両・同一配送回の物資再配分でη上界を改善。')
    if result.get('certified'):
        result['etaStar']=improved
    return result



def _integer_allocation_lower_bound(c, p1, time_limit):
    """Certified global LOWER bound: drop every routing/truck assignment,
    but retain *integer* per-shelter kit totals, mandatory minimum quantities,
    demand caps, and total inventory. The feasible region contains ALL full
    P0 solutions, so a dual bound here is a valid P0 eta lower bound.
    Never use a feasible incumbent from this relaxation as a lower bound.
    """
    from scipy.optimize import milp,Bounds,LinearConstraint
    from scipy.sparse import coo_matrix
    rows=c['rows'];n=len(rows);a=c['a'];rho=c['rho'];delta=c['delta'];w=1/(1-a)
    active=[i for i,row in enumerate(rows) if row['remaining']>=delta]
    if not active:return 0.
    mandatory=set(i for i in active if not rows[i]['visited'])
    fleet_cap=c['rounds']*sum(t['capacityKits'] for t in c['fleet'])
    upper=[min(row['remaining'],c['rounds']*max(t['capacityKits'] for t in c['fleet'])) if i in active else 0
            for i,row in enumerate(rows)]
    lower=[delta if i in mandatory else 0 for i in range(n)]
    if any(u<l for u,l in zip(upper,lower)):
        return None
    obj=np.zeros(n+1)
    for i,row in enumerate(rows):
        if row['demand']>0:obj[i]=-rho*weight(row,a)/row['demand']
    obj[n]=1.
    rr=[];cc=[];vv=[];low=[];high=[]
    def add(terms,l=-np.inf,h=np.inf):
        k=len(low);low.append(l);high.append(h)
        for i,v in terms:
            if v:rr.append(k);cc.append(i);vv.append(v)
    add([(i,1) for i in range(n)],h=min(c['available'],fleet_cap))
    for i in active:
        row=rows[i]
        add([(i,weight(row,a)/row['demand']),(n,1)],l=weight(row,a)*(aspiration(row,a)-row['stock']/row['demand']))
    mat=coo_matrix((vv,(rr,cc)),shape=(len(low),n+1)).tocsr()
    lb=np.asarray(lower+[-np.inf],dtype=float)
    ub=np.asarray(upper+[np.inf],dtype=float)
    integ=np.asarray([1]*n+[0],dtype=np.intc)
    try:
        sol=milp(c=obj,integrality=integ,bounds=Bounds(lb,ub),
            constraints=LinearConstraint(mat,np.asarray(low),np.asarray(high)),
            options={'time_limit':float(time_limit),'mip_rel_gap':0.001,'presolve':True})
    except Exception:return None
    dual=getattr(sol,'mip_dual_bound',None)
    if dual is None or not math.isfinite(float(dual)):
        return None
    constant=rho*sum(weight(r,a)*(aspiration(r,a)-r['stock']/r['demand']) for r in rows if r['demand']>0)
    return max(0.,float(dual)+constant-float(p1['f1']))


def _preflight(clean, p1):
    rows=clean['rows'];T=clean['trucks'];R=clean['rounds'];delta=clean['delta']
    capacities=[v['capacityKits'] for v in clean['fleet']]
    active=[i for i,row in enumerate(rows) if row['remaining']>=delta]
    mandatory=[i for i in active if not rows[i]['visited']]
    if not active:return active,mandatory,'終了：追加可能な残余需要なし'
    # rev27: achieving aspiration rate is a recorded result, NOT an automatic
    # reason to stop when demand, stock, trucks and rounds remain.
    if clean['available']<delta:return active,mandatory,'一時停止：最小配送量未満の在庫'
    if not any(q>=delta for q in capacities):return active,mandatory,'一時停止：最小配送量を運べる車両がない'
    if clean['available']<delta*len(mandatory):
        return active,mandatory,'構造的実行不能：必須訪問分の在庫不足'
    if R*sum(q//delta for q in capacities)<len(mandatory):
        return active,mandatory,'構造的実行不能：必須訪問の車両枠不足'
    return active,mandatory,None


def _greedy_time_feasible_seed(c, base, common):
    """Conservative assignment seed for large MILPs that time out.

    Every route's 20km/h hub-star upper-bound, loading waves, stock and capacity
    is checked. Never reported as a proven MILP optimum or exact route-window
    feasibility. The visit-window earliest-finish test is only necessary.
    """
    from p2_kit_optimizer import HUBS
    from kit_planning import ROAD_SPEED_KMH,LOADING_MIN,PREP_MIN,UNLOADING_MIN_PER_KIT
    prep_min=c.get('stopWorkMinutes',PREP_MIN)
    rows=c['rows'];T=c['trucks'];R=c['rounds'];delta=c['delta'];fleet=c['fleet'];N=len(rows)
    hs=c['hubStockKits'][:] if c.get('hubStockKits') is not None else [c['available'],c['available']]
    available=c['available'];left=[r['remaining'] for r in rows];used=[0]*N
    x=[[{} for _ in range(T)] for _ in range(R)]
    cap=[[v['capacityKits'] for v in fleet] for _ in range(R)]
    times=[[0. for _ in range(T)] for _ in range(R)]
    def hub(t):return fleet[t].get('hub',0)
    def km(i,t):
        h=HUBS[hub(t)];r=rows[i]
        return abs(r['lat']-h['lat'])*111.32+abs(r['lng']-h['lng'])*111.32*math.cos(math.radians((r['lat']+h['lat'])/2))
    def waves(r):
        if not any(x[r][t] for t in range(T)):return 0
        return max(math.ceil(sum(bool(x[r][t]) and hub(t)==h for t in range(T))/c['loadingParallel'][h]) for h in (0,1))
    def makespans():return [(max(times[r]) if T else 0)+LOADING_MIN*waves(r) for r in range(R)]
    def allowed():
        m=makespans();return (c['maxRoundMinutes'] is None or max(m)<=c['maxRoundMinutes']+1e-7) and (c['maxTotalMinutes'] is None or sum(m)<=c['maxTotalMinutes']+1e-7)
    def assign(i,r,t,q):
        if q<=0 or cap[r][t]<q or hs[hub(t)]<q or availableLeft[0]<q:return False
        if i in x[r][t]:added=False
        else:
            if any(i in x[r][tt] for tt in range(T)):return False
            if q<delta:return False
            window=c['visitWindows'].get(rows[i]['name'])
            if window and LOADING_MIN+km(i,t)/ROAD_SPEED_KMH*60+prep_min+UNLOADING_MIN_PER_KIT*q>window[1]:return False
            added=True
        x[r][t][i]=x[r][t].get(i,0)+q
        cap[r][t]-=q;hs[hub(t)]-=q;availableLeft[0]-=q;left[i]-=q;used[i]+=q
        times[r][t]+=(prep_min+2*km(i,t)/ROAD_SPEED_KMH*60 if added else 0)+UNLOADING_MIN_PER_KIT*q
        if not allowed():
            if added:del x[r][t][i]
            else:x[r][t][i]-=q
            cap[r][t]+=q;hs[hub(t)]+=q;availableLeft[0]+=q;left[i]+=q;used[i]-=q
            times[r][t]-=(prep_min+2*km(i,t)/ROAD_SPEED_KMH*60 if added else 0)+UNLOADING_MIN_PER_KIT*q
            return False
        return True
    availableLeft=[available]
    mandatory=[i for i,v in enumerate(rows) if not v['visited'] and v['remaining']>=delta]
    # Harder distant shelters first, then earliest rounds and nearer hubs.
    mandatory.sort(key=lambda i:-min(km(i,t) for t in range(T)))
    for i in mandatory:
        candidates=sorted(((r,t) for r in range(R) for t in range(T)),
            key=lambda rt:(rt[0],times[rt[0]][rt[1]]+2*km(i,rt[1])/ROAD_SPEED_KMH*60,rt[1]))
        if not any(assign(i,r,t,delta) for r,t in candidates):return None
    # Increment all already-visited shelters toward the most under-supplied
    # normalized rate. Chunk size keeps O(100 shelters) realistic.
    for iteration in range(10000):
        candidates=[]
        for i,v in enumerate(rows):
            if left[i]<=0:continue
            deficit=aspiration(v,c['a'])-(v['stock']+used[i])/v['demand']
            if deficit<=-0.01:continue
            for r in range(R):
                for t in range(T):
                    if i not in x[r][t]:continue
                    availableQty=min(left[i],cap[r][t],hs[hub(t)],availableLeft[0])
                    if availableQty>0:candidates.append((-deficit,r,t,i,availableQty))
        if not candidates:break
        _,r,t,i,q=min(candidates)
        # Increment 50 kits or less; never exceed the target coverage by much.
        target=math.ceil(max(1,aspiration(rows[i],c['a'])*rows[i]['demand']-rows[i]['stock']-used[i]))
        q=min(q,max(1,min(50,target)))
        if not assign(i,r,t,q):
            # Avoid retrying a full-time route by setting its remaining capacity
            # to zero; this only affects the seed heuristic.
            cap[r][t]=0
    assignments=[]
    for r in range(R):
        for t in range(T):
            if not x[r][t]:continue
            assignments.append(dict(round=r+1,truck=t+1,visits=[dict(index=i,kits=q) for i,q in x[r][t].items()],
                loadKits=sum(x[r][t].values()),vehicleType=fleet[t]['type'],capacityKits=fleet[t]['capacityKits']))
    if not assignments or not any(a['round']==1 for a in assignments):return None
    f1=f1_score(rows,used,c['a'],c['rho'],c['delta']);gap=max(0.,f1-base['f1'])
    return dict(common,status='heuristic_feasible_upper_bound',feasible=True,certified=False,
        certifiedConservativeBound=False,etaStar=None,etaUpperBound=gap,etaLowerBound=None,
        f1Feasible=f1,assignment=assignments,plannedAdditions=used,vehiclesUsed=len(assignments),totalKits=sum(used),
        reason='MILP探索で解を確定できず、安全側の配送時間条件を満たす参考配分を作成。最適性未証明。')


def _optimize_p0_kits_core(payload, *, time_limit=None, relative_gap=None, clean=None, p1=None, objective_mode="f1", fairness_cap=None, minimum_total=None):
    # Both /api/p0-optimize and /api/p2-kits must honor the saved P0 controls.
    # Do not allow unlimited solver time through unvalidated user input.
    try:
        time_limit=float((payload or {}).get('p0TimeLimitSec',60) if time_limit is None else time_limit)
        gap_percent=float((payload or {}).get('p0MipGapPercent',0.2) if relative_gap is None else 100*relative_gap)
    except (TypeError,ValueError,OverflowError):
        raise KitInputError('P0計算時間・許容ギャップを確認してください。')
    if not math.isfinite(time_limit) or not 5<=time_limit<=60 or not math.isfinite(gap_percent) or not (0.0 if relative_gap is not None else 0.1)<=gap_percent<=10:
        raise KitInputError('P0計算時間は5～60秒、最適性許容ギャップは0.1～10%です。')
    relative_gap=gap_percent/100.0
    c=clean if clean is not None else clean_input(payload)
    stop_min=c.get('stopWorkMinutes',5.0)

    base=p1 if p1 is not None else solve_p1(c)
    n=len(c['rows']);T=c['trucks'];R=c['rounds'];slots=T*R
    capacities=[v['capacityKits'] for v in c['fleet']]
    delta=c['delta'];a=c['a'];rho=c['rho'];w=1/(1-a)
    active,mandatory,problem=_preflight(c,base)
    has_extra=any((c.get('hubStockKits') is not None,c.get('maxRoundMinutes') is not None,c.get('maxTotalMinutes') is not None,bool(c.get('visitWindows'))))
    common=dict(model=P0_MODEL_NAME,scope=('hub-stock-and-conservative-time-screen' if has_extra else 'pooled-kit-assignment-basic'),
                minDeliveryKg=float((payload or {}).get('p0MinimumKg',delta*KIT_KG)),
                minDeliveryInterpretation='integer_4.5kg_complete_kits_ceiling',
                effectiveMinKg=float(delta*KIT_KG),
                f1Star=base['f1'],mandatoryCount=len(mandatory),activeCount=len(active),
                vehicleCapacityKits=max(capacities),fleet=c['fleet'],truckCount=T,maxRounds=R,deltaKits=delta,
                availableKits=c['available'],requiredMinimumKits=delta*len(mandatory),
                totalPossibleVisitSlots=R*sum(q//delta for q in capacities),
                timeLimitSec=time_limit,mipGapPercent=gap_percent,
                hubStockKits=c.get('hubStockKits'),maxRoundMinutes=c.get('maxRoundMinutes'),maxTotalMinutes=c.get('maxTotalMinutes'),loadingParallel=c.get('loadingParallel'),visitWindowsCount=len(c.get('visitWindows') or {}),
                limitations=['道路・時間窓を含む完全な経路MILPではなく、安全側の往復上界による時間検証。P2は生成経路で再検証',
                             '教授論文の連続量xに対し、本アプリは完成キットの整数配送量xを採用',
                             '最大配送回数Rmaxと最小量δはP1・P0・P2で共通、現在回はh=1のみ',
                             '原論文の品目ごとの需要・車両への詳細な配送弧／積込時間制約は実装していない'])
    if problem:
        return dict(common,status='stopped' if '終了' in problem or '一時停止' in problem else 'precheck_infeasible',
                    reason=problem,feasible=False,certified=False,etaStar=None,
                    etaUpperBound=None,etaLowerBound=None,assignment=[])
    if n*slots>MAX_ASSIGNMENT_CELLS:
        return dict(common,status='not_solved',feasible=False,certified=False,etaStar=None,
                    etaUpperBound=None,etaLowerBound=None,assignment=[],
                    reason=f'計算量上限：避難所×車両×配送回={n*slots} > {MAX_ASSIGNMENT_CELLS}。条件を縮小してください。')
    # Variables x_iks (integer complete kits), y_iks (binary visits),
    # v_s (binary dispatch), u_r (binary used round), unrestricted theta.
    x0=0;y0=n*slots;v0=2*n*slots;u0=v0+slots;theta=u0+R;N=theta+1
    use_time=c.get('maxRoundMinutes') is not None or c.get('maxTotalMinutes') is not None
    h0=N if use_time else None
    lam0=(N+R) if use_time else None
    if use_time:N+=R*2
    def xx(i,s):return x0+i*slots+s
    def yy(i,s):return y0+i*slots+s
    def vv(s):return v0+s
    def uu(r):return u0+r
    def slot(t,r):return r*T+t
    def capacity(s):return capacities[s%T]
    lo=np.zeros(N);hi=np.zeros(N);integ=np.ones(N,dtype=np.intc)
    lo[theta]=-np.inf;hi[theta]=np.inf;integ[theta]=0
    if use_time:
        for r in range(R):
            integ[h0+r]=0;hi[h0+r]=1000000
            hi[lam0+r]=T
    for i,row in enumerate(c['rows']):
        for s in range(slots):
            hi[xx(i,s)]=min(capacity(s),row['remaining']) if i in active else 0
            hi[yy(i,s)]=1 if i in active else 0
            # Necessary earliest-finish window test (not complete sequencing).
            window=c.get('visitWindows',{}).get(row['name'])
            if window and c['fleet'][s%T].get('hub') is not None:
                from p2_kit_optimizer import HUBS
                from kit_planning import LOADING_MIN,PREP_MIN,UNLOADING_MIN_PER_KIT,ROAD_SPEED_KMH
                h=HUBS[c['fleet'][s%T]['hub']]
                km=abs(row['lat']-h['lat'])*111.32+abs(row['lng']-h['lng'])*111.32*math.cos(math.radians((row['lat']+h['lat'])/2))
                if LOADING_MIN+km/ROAD_SPEED_KMH*60+stop_min+UNLOADING_MIN_PER_KIT*delta>window[1]:
                    hi[xx(i,s)]=0;hi[yy(i,s)]=0
    hi[v0:u0]=1;hi[u0:theta]=1
    if objective_mode not in ("f1", "max_total"):
        raise KitInputError('P0補助問題の計算目的が不正です。')
    co=np.zeros(N)
    if objective_mode=="f1":
        co[theta]=1
        for i,row in enumerate(c['rows']):
            if row['demand']>0:
                for sl in range(slots):co[xx(i,sl)]=-rho*weight(row,a)/row['demand']
    else:
        # P0′：same feasibility MILP, maximise integer-kit delivery quantity.
        # The F1 inequality is installed below (after declaring `add`).
        for i in active:
            for sl in range(slots):co[xx(i,sl)]=-1
    rr=[];cc=[];value=[];low=[];high=[]
    def add(terms,l=-np.inf,h=np.inf):
        j=len(low);low.append(l);high.append(h)
        for col,val in terms:
            if val:rr.append(j);cc.append(col);value.append(float(val))
    if objective_mode=="max_total":
        if fairness_cap is None or not math.isfinite(float(fairness_cap)):
            raise KitInputError('P0′の公平特性上限が不正です。')
        # F1(s) = theta + ρ Σ_k w_k(a - (stock_k + Σ_s x_ks)/d_k).
        # θ + Σ[-ρ w_k / d_k] x_ks <= cap - ρ Σ w_k(a-stock_k/d_k).
        constant=rho*sum(weight(r,a)*(aspiration(r,a)-r['stock']/r['demand'])
                         for r in c['rows'] if r['demand']>0)
        add([(theta,1.0)]+[(xx(i,sl),-rho*weight(c['rows'][i],a)/c['rows'][i]['demand'])
             for i in active for sl in range(slots)],h=float(fairness_cap)-constant+1e-7)
    # Shared stock (53): necessary for the full two-depot formulation, not
    # proof of either individual depot's stock availability.
    add(((xx(i,s),1) for i in active for s in range(slots)),h=c['available'])
    if minimum_total is not None:
        add(((xx(i,s),1) for i in active for s in range(slots)),l=int(minimum_total))
    if c.get('hubStockKits') is not None:
        for h in (0,1):
            add(((xx(i,s),1) for i in active for s in range(slots) if c['fleet'][s%T]['hub']==h),h=c['hubStockKits'][h])
    for i,row in enumerate(c['rows']):
        if i not in active:continue
        # Effective residual and upper bound (52), including at most R visits.
        add(((xx(i,s),1) for s in range(slots)),h=min(row['remaining'],R*max(capacities)))
        if i in mandatory:add(((yy(i,s),1) for s in range(slots)),l=1)
        for r in range(R):
            add(((yy(i,slot(t,r)),1) for t in range(T)),h=1)  # (58)
        for s in range(slots):
            add([(xx(i,s),1),(yy(i,s),-delta)],l=0)   # (55) lower
            add([(xx(i,s),1),(yy(i,s),-min(capacity(s),row['remaining']))],h=0) # (55) upper
            add([(yy(i,s),1),(vv(s),-1)],h=0)         # (57)
        # tight theta epigraph (46), same K+ as P1 (28)
        add([(theta,1)]+[(xx(i,s),weight(row,a)/row['demand']) for s in range(slots)],
            l=weight(row,a)*(aspiration(row,a)-row['stock']/row['demand']))
    for r in range(R):
        for t in range(T):
            s=slot(t,r)
            add([(xx(i,s),1) for i in active]+[(vv(s),-capacities[t])],h=0)    # (56)
            add([(vv(s),1),(uu(r),-1)],h=0)                # (59)
            add([(vv(s),1)]+[(yy(i,s),-1) for i in active],h=0) # (39)
        add([(uu(r),1)]+[(vv(slot(t,r)),-1) for t in range(T)],h=0) # (60)
        if r<R-1:add([(uu(r+1),1),(uu(r),-1)],h=0) # (61)
    add([(uu(0),1)],l=1) # (62): current round must be used
    # Symmetry removal (83) valid only for identical pooled vehicles.
    for r in range(R):
        for t in range(T-1):
            if (capacities[t]==capacities[t+1] and
                c['fleet'][t].get('hub')==c['fleet'][t+1].get('hub')):
                add([(vv(slot(t+1,r)),1),(vv(slot(t,r)),-1)],h=0)
    if use_time:
        # For the fixed 20 km/h city-block metric, returning to the hub after
        # EACH shelter is an UPPER bound on the fastest actual tour duration.
        # Enforcing this upper bound is conservative (sufficient, not necessary).
        from p2_kit_optimizer import HUBS
        from kit_planning import ROAD_SPEED_KMH,LOADING_MIN,PREP_MIN,UNLOADING_MIN_PER_KIT
        for r in range(R):
            for h in (0,1):
                add([(lam0+r,-c['loadingParallel'][h])]+[(vv(slot(t,r)),1)
                    for t in range(T) if c['fleet'][t].get('hub')==h],h=0)
            add([(lam0+r,1)]+[(vv(slot(t,r)),-1) for t in range(T)],h=0)
            for t in range(T):
                s=slot(t,r);hub=c['fleet'][t].get('hub',0)
                terms=[(h0+r,1),(lam0+r,-LOADING_MIN)]
                for i in active:
                    shelter=c['rows'][i];hobj=HUBS[hub]
                    km=abs(shelter['lat']-hobj['lat'])*111.32 + abs(shelter['lng']-hobj['lng'])*111.32*math.cos(math.radians((shelter['lat']+hobj['lat'])/2))
                    terms.append((yy(i,s),-(stop_min+2*km/ROAD_SPEED_KMH*60)))
                    terms.append((xx(i,s),-UNLOADING_MIN_PER_KIT))
                add(terms,l=0)
            if c.get('maxRoundMinutes') is not None:add([(h0+r,1)],h=c['maxRoundMinutes'])
        if c.get('maxTotalMinutes') is not None:add([(h0+r,1) for r in range(R)],h=c['maxTotalMinutes'])
        # Custom shelter windows are checked against actual P2 visit order.
        # They are NOT an exact time-window MILP and are not certified as such.
    A=coo_matrix((value,(rr,cc)),shape=(len(low),N)).tocsr()
    try:
        sol=milp(c=co,integrality=integ,bounds=Bounds(lo,hi),
            constraints=LinearConstraint(A,np.asarray(low),np.asarray(high)),
            options={'time_limit':float(time_limit),'mip_rel_gap':relative_gap,'presolve':True})
    except Exception as e:
        return dict(common,status='solver_error',feasible=False,certified=False,etaStar=None,
                    etaUpperBound=None,etaLowerBound=None,assignment=[],reason=str(e)[:180])
    if sol.x is None:
        dual=getattr(sol,'mip_dual_bound',None)
        const=rho*sum(weight(r,a)*(aspiration(r,a)-r['stock']/r['demand']) for r in c['rows'] if r['demand']>0)
        bound=(max(0.,float(dual)+const-base['f1']) if dual is not None and math.isfinite(float(dual)) else None)
        if sol.status!=2 and minimum_total is None and c.get('hubStockKits') is not None and objective_mode=='f1':
            seed=_greedy_time_feasible_seed(c,base,common)
            if seed is not None:return seed
        return dict(common,status='infeasible' if sol.status==2 else 'no_incumbent',feasible=False,certified=False,
                    etaStar=None,etaUpperBound=None,etaLowerBound=(None if use_time else bound),assignment=[],
                    solverStatus=int(sol.status),reason=('MILPが実行不能であることを証明しました。' if sol.status==2 else '計算時間内に実行可能解を確認できませんでした。'))
    X=sol.x;additions=[0]*n;assignment=[];used=0
    for r in range(R):
        for t in range(T):
            s=slot(t,r)
            if X[vv(s)]<.5:continue
            visits=[]
            for i in active:
                if X[yy(i,s)]>.5:
                    q=int(round(X[xx(i,s)]))
                    visits.append(dict(index=i,kits=q))
                    additions[i]+=q
            if visits:
                used+=1
                assignment.append(dict(round=r+1,truck=t+1,visits=visits,
                                       loadKits=sum(v['kits'] for v in visits),
                                       vehicleType=c['fleet'][t]['type'],capacityKits=capacities[t]))
    # Independent recheck on the rounded app-specific integer plan.
    if (any(v['kits']<delta for a0 in assignment for v in a0['visits'])
        or any(a0['loadKits']>capacities[a0['truck']-1] for a0 in assignment)
        or any(additions[i]>c['rows'][i]['remaining'] for i in range(n))
        or sum(additions)>c['available']
        or any(additions[i]<delta for i in mandatory)
        or not any(a0['round']==1 for a0 in assignment)
        or any(len({v['index'] for a0 in assignment if a0['round']==r for v in a0['visits']}) !=
               sum(len(a0['visits']) for a0 in assignment if a0['round']==r) for r in range(1,R+1))):
        return dict(common,status='incumbent_validation_failed',feasible=False,certified=False,
                    etaStar=None,etaUpperBound=None,etaLowerBound=None,assignment=[],
                    reason='最小配送量、訪問保証または車両容量の検証に失敗しました。')
    if c.get('hubStockKits') is not None:
        if any(sum(a0['loadKits'] for a0 in assignment if c['fleet'][a0['truck']-1]['hub']==h)>c['hubStockKits'][h] for h in (0,1)):
            raise KitInputError('拠点別の在庫制約を満たさない計算結果です。')
    f1=f1_score(c['rows'],additions,a,rho,delta)
    if objective_mode=="max_total" and f1>float(fairness_cap)+2e-5:
        raise KitInputError('P0′の最適化結果がF1上限を守っていません。')
    eta_upper=max(0.,float(f1-base['f1']))
    dual=getattr(sol,'mip_dual_bound',None)
    constant=rho*sum(weight(r,a)*(aspiration(r,a)-r['stock']/r['demand']) for r in c['rows'] if r['demand']>0)
    eta_lower=(max(0.,float(dual)+constant-base['f1'])
               if dual is not None and math.isfinite(float(dual)) else None)
    mipgap=getattr(sol,'mip_gap',None)
    certified=bool(sol.status==0 and mipgap is not None and math.isfinite(float(mipgap)) and float(mipgap)<=relative_gap+1e-7)
    return dict(common,status='optimal_with_tolerance' if certified else 'feasible_upper_bound',
        feasible=True,certified=(certified and not use_time and not c.get('visitWindows')),etaStar=eta_upper if certified and not use_time and not c.get('visitWindows') else None,
        certifiedConservativeBound=bool(certified and use_time),
        etaUpperBound=eta_upper,etaLowerBound=(None if use_time or c.get('visitWindows') else eta_lower),
        f1Feasible=float(f1),assignment=assignment,plannedAdditions=additions,
        mipRelativeGap=float(mipgap) if mipgap is not None else None,
        solverStatus=int(sol.status),mipDualBound=(float(dual) if dual is not None and math.isfinite(float(dual)) else None),vehiclesUsed=used,totalKits=sum(additions),
        reason=('経路上界による時間条件を満たす実行可能案。訪問時間帯はP2で最終確認。最適性は未証明。' if use_time or c.get('visitWindows') else
                'MILPの指定許容誤差内で最小実装可能性ギャップを確認。' if certified else
                '実行可能な上界のみ。最小ギャップη*は未証明。'))


def _sample_allocations(c, result, max_samples=24):
    """Enumerate *genuinely feasible* neighboring allocations without re-solving.

    Moving integer kits between two ALREADY visited shelters on the SAME
    truck and trip preserves visit/dispatch, mandatory coverage, vehicle and hub
    loads, and conservative route and unloading durations. Demand bounds and
    the minimum 3-kit drop are checked. Thus every sampled plan respects the
    P0 constraints satisfied by the incumbent. This is sampling, NOT a proven
    eta interval over all feasible plans and not an independent MILP solution.
    """
    if not result.get('feasible') or not result.get('assignment'):
        return []
    rows=c['rows'];base=list(result['plannedAdditions']);delta=c['delta']
    p1_f1=result['f1Star'];cur_eta=result['etaUpperBound']
    seen={tuple(base)}
    samples=[dict(label='P0算出案',f1=float(result['f1Feasible']),eta=float(cur_eta),
                  changes=[],source='incumbent')]
    # For the same truck-and-round, same total mass -> all conservative time
    # formulas and loading wave counts are invariant. No new visits introduced.
    for assignment in result['assignment']:
        stops=assignment['visits']
        for fromstop in stops:
            src=int(fromstop['index']);src_kits=int(fromstop['kits'])
            for tostop in stops:
                dstidx=int(tostop['index'])
                if src==dstidx:continue
                dst_kits=int(tostop['kits'])
                slack_source=src_kits-delta
                slack_dest=rows[dstidx]['remaining']-base[dstidx]
                transferable=min(slack_source,slack_dest)
                if transferable<=0:continue
                # A small and a large perturbation exposes a range with a
                # tiny number of sampled alternatives and no second MILP.
                for amount in sorted({1, min(3,transferable),min(10,transferable),transferable}):
                    if amount<=0 or amount>transferable:continue
                    new=base.copy();new[src]-=amount;new[dstidx]+=amount
                    sig=tuple(new)
                    if sig in seen:continue
                    seen.add(sig)
                    f1=float(f1_score(rows,new,c['a'],c['rho'],delta))
                    eta=max(0.,f1-p1_f1)
                    samples.append(dict(label=f'候補{len(samples)}',f1=f1,eta=eta,
                        changes=[{'name':rows[src]['name'],'changeKits':-amount},
                                 {'name':rows[dstidx]['name'],'changeKits':amount}],
                        source='same-truck-transfer'))
                    if len(samples)>=max_samples:break
                if len(samples)>=max_samples:break
            if len(samples)>=max_samples:break
        if len(samples)>=max_samples:break
    return samples


def _optimize_p0_kits_previous(payload, *, time_limit=None, relative_gap=None, clean=None, p1=None):
    """P0 incumbent upper bound, rigorously valid relaxation lower bound,
    and a clearly labeled set of feasible allocation samples.

    The relaxation removes upper-bound travel-time approximations and time
    windows, keeping all inventory, vehicle, mandatory-visit and kit constraints.
    Therefore its MILP dual bound never exceeds the unknown actual P0 minimum
    under the full time restrictions. It is safe but possibly weak (0).
    """
    c=clean if clean is not None else clean_input(payload)
    base=p1 if p1 is not None else solve_p1(c)
    requested=float((payload or {}).get('p0TimeLimitSec',60) if time_limit is None else time_limit)
    if not math.isfinite(requested) or requested<5 or requested>60:
        raise KitInputError('P0計算時間は5～60秒です。')
    has_time=any((c.get('maxRoundMinutes') is not None,
                  c.get('maxTotalMinutes') is not None,bool(c.get('visitWindows'))))
    # Partition the requested total time: two DIFFERENT certified lower
    # bounds (route-free integer allocation + optional relaxed full P0), then
    # the conservative feasible P0 search. Never represent either as proof of
    # road-network global optimality.
    integer_budget=min(5.,requested*.18) if requested>=10 else 0.
    relax_budget=min(10.,requested*.18) if has_time and requested>=28 else 0.
    main_budget=max(5.,requested-relax_budget-integer_budget)
    result=_optimize_p0_kits_core(payload,time_limit=main_budget,
                                 relative_gap=relative_gap,clean=c,p1=base)
    # The default/actual requested total is surfaced, not the split.
    result['timeLimitSec']=requested
    result['solverBudgetSec']=main_budget
    result['boundBudgetSec']=relax_budget
    result['integerBoundBudgetSec']=integer_budget
    if has_time:
        lower=0.
        source='P1の理想値に基づく一般下限（0）'
        if relax_budget>=5:
            relaxed=dict(c,maxRoundMinutes=None,maxTotalMinutes=None,visitWindows={})
            try:
                rr=_optimize_p0_kits_core(payload,time_limit=relax_budget,
                       relative_gap=relative_gap,clean=relaxed,p1=base)
                val=rr.get('etaLowerBound')
                if val is not None and math.isfinite(float(val)):
                    lower=max(0.,float(val));source='時間制約を除いた緩和P0の双対下限'
            except (ValueError,TypeError,ArithmeticError):
                pass
        # A conservative MILP restriction cannot prove global optimality of
        # the actual routing model. Never mark it as eta* even if its gap is 0.
        result['etaLowerBound']=lower
        result['etaLowerSource']=source
        result['certified']=False
        result['etaStar']=None
    else:
        if result.get('etaLowerBound') is None:result['etaLowerBound']=0.
        result['etaLowerSource']='P0整数最適化の双対下限' if result.get('etaLowerBound')!=0. else '一般下限（0）'
    # Take the stronger of the valid relaxation bounds. The integer-only
    # bound can reveal a nonzero minimum gap even when the huge P0 relaxation
    # times out without a useful dual certificate.
    if integer_budget>=1:
        lower_integer=_integer_allocation_lower_bound(c,base,integer_budget)
        result['etaIntegerAllocationLowerBound']=lower_integer
        if lower_integer is not None and (result.get('etaLowerBound') is None or
                                         lower_integer>result['etaLowerBound']+1e-9):
            result['etaLowerBound']=lower_integer
            result['etaLowerSource']='施設別の整数配分緩和MILPの双対下限'
    else:
        result['etaIntegerAllocationLowerBound']=None
    if result.get('feasible') and result.get('etaUpperBound') is not None:
        result=_refine_p0_incumbent(c,result)
        if result['etaLowerBound'] is not None and result['etaLowerBound']>result['etaUpperBound']+1e-5:
            raise KitInputError('P0の上下界が逆転しました。解と双対下限を再検証してください。')
        result['etaLowerBound']=min(result['etaUpperBound'],result['etaLowerBound']) if result['etaLowerBound'] is not None else None
        result['etaRangeGap']=(max(0.,result['etaUpperBound']-result['etaLowerBound'])
            if result['etaLowerBound'] is not None else None)
        result['candidateSamples']=_sample_allocations(c,result)
        result['sampleCount']=len(result['candidateSamples'])
        result['sampleEtaMin']=min(x['eta'] for x in result['candidateSamples'])
        result['sampleEtaMax']=max(x['eta'] for x in result['candidateSamples'])
    else:
        result['etaRangeGap']=None
        result['candidateSamples']=[]
        result['sampleCount']=0
        result['sampleEtaMin']=None
        result['sampleEtaMax']=None
    # A computable certificate, with no false claim of P2/global route optimality.
    upper=result.get('etaUpperBound');lower=result.get('etaLowerBound')
    diff=result.get('etaRangeGap')
    result['etaBoundRelativePercent']=(100.*diff/max(abs(float(upper)),1e-9)
        if diff is not None and upper is not None else None)
    result['etaBoundStatus']=('上下界未取得' if upper is None or lower is None else
        '計算上の上下界が一致（実道路経路の最適性は別）' if diff<=1e-6 else
        '未証明：η上界と下界の間に幅があります')
    result['etaRelaxedIsProofOfP2Route']=False
    result['candidateSampleNote']='同一条件で実行可能な配分案の一部を比較。候補の最小・最大ηは全実行可能領域の厳密範囲ではありません。'
    result['etaRangeNote']='ηの下限値は時間制約を緩和した理論下限、上限値は保守的時間条件を満たす配送案。経路を含む全体モデルの最適性は未証明です。' if has_time else 'MILPの双対下限と実行可能解の上限です。'
    result['p0InputSignature']=p0_problem_signature(payload,clean=c)
    result['p0AlgorithmRevision']=P0_ALGORITHM_REVISION
    return result


# --- rev27 (P0′) total-supply maximisation under P2's identical fairness bound ---
def optimize_p0prime_kits(payload, *, clean, p1, p0, delta_f1=0.0):
    """Return an integer-kit P0′ incumbent for the same reduced assignment MILP.

    For every P2 invocation we use F1(s) <= P0 feasible incumbent F1 + Δ.
    This is safe even when η* remains unproven; in that case the theoretical
    rev27 F1*+η* cap is NOT certified, and neither is full road-route optimum.
    """
    if not p0.get('feasible'):
        raise KitInputError('P0が実行不能なためP0′を計算できません。')
    clean=dict(clean,maxRoundMinutes=None,maxTotalMinutes=None,visitWindows={})
    rows=clean['rows'];delta=clean['delta'];stock=clean['available'];R=clean['rounds']
    total_cap=min(stock,
                  sum(int(r['remaining']) for r in rows if r['remaining']>=delta),
                  R*sum(v['capacityKits'] for v in clean['fleet']))
    cap=float(p0['f1Feasible'])+float(delta_f1)
    old=int(sum(p0['plannedAdditions']))
    if old>total_cap:
        raise KitInputError('P0の配送量がP0′の物理上限を超えています。')
    if old==total_cap:
        return dict(status='upper_bound_reached',feasible=True,totalKits=old,
                    upperBoundKits=total_cap,maxCertifiedReduced=True,
                    fullRouteCertified=False,assignment=p0['assignment'],
                    plannedAdditions=p0['plannedAdditions'],f1=float(p0['f1Feasible']),
                    f1Cap=cap,delta=delta_f1,fromP0=True,
                    note='在庫・需要・車両容量からの上界に到達。実道路経路の最適性は別途検証。')
    budget=min(25.0,max(5.0,float((payload or {}).get('p0PrimeTimeLimitSec',12))))
    answer=_optimize_p0_kits_core(payload,time_limit=budget,relative_gap=0.001,
                                  clean=clean,p1=p1,objective_mode='max_total',fairness_cap=cap)
    if not answer.get('feasible') or not answer.get('plannedAdditions'):
        return dict(status='p0prime_incumbent_fallback',feasible=True,totalKits=old,
                    upperBoundKits=total_cap,maxCertifiedReduced=False,
                    fullRouteCertified=False,assignment=p0['assignment'],
                    plannedAdditions=p0['plannedAdditions'],f1=float(p0['f1Feasible']),
                    f1Cap=cap,delta=delta_f1,fromP0=True,
                    note='P0′の時間内に新たな実行可能解を得られず、P0案を暫定使用。最大性は未証明。')
    found=int(sum(answer['plannedAdditions']))
    if found<old:
        return dict(status='p0prime_lower_than_p0_fallback',feasible=True,
                    totalKits=old,upperBoundKits=total_cap,maxCertifiedReduced=False,
                    fullRouteCertified=False,assignment=p0['assignment'],
                    plannedAdditions=p0['plannedAdditions'],f1=float(p0['f1Feasible']),
                    f1Cap=cap,delta=delta_f1,fromP0=True,
                    note='P0案より少ない暫定解だったためP0案を維持。最大性未証明。')
    # Because the minimisation objective is -totalKits, with integral totals,
    # solver's dual bound can sometimes prove the incumbent maximises boxes
    # even when the relative MILP gap criterion is not met.
    dual=answer.get("mipDualBound")
    certified=found==total_cap or (dual is not None and math.floor(-float(dual)+1e-6)<=found)
    return dict(status='reduced_milp_optimal' if certified else 'reduced_milp_incumbent',
                feasible=True,totalKits=found,upperBoundKits=total_cap,
                maxCertifiedReduced=certified,fullRouteCertified=False,
                assignment=answer['assignment'],plannedAdditions=answer['plannedAdditions'],
                f1=float(answer['f1Feasible']),f1Cap=cap,delta=delta_f1,fromP0=False,
                note=('同一P0の整数・車両制約で最大量を計算。実道路経路全体の最適性は未証明。'
                     if certified else '時間内に得た最大総量の暫定下界。全体最大性は未証明。'))


def optimize_p0_kits(payload, *, time_limit=None, relative_gap=None, clean=None, p1=None):
    original=clean if clean is not None else clean_input(payload)
    basic=dict(original,maxRoundMinutes=None,maxTotalMinutes=None,visitWindows={})
    base=p1 or solve_p1(original)
    seconds=float(payload.get('p0TimeLimitSec',60) if time_limit is None else time_limit)
    if not 5<=seconds<=60:raise KitInputError('P0計算時間は5～60秒です。')
    # Spend the requested time on the reduced allocation certificate, not only
    # the former hard-coded three-second attempt. A certified aggregate optimum
    # with a dispatch witness is also optimal for the complete reduced model.
    aggregate_seconds=min(20.,seconds*.5)
    result=_aggregate_dispatch(payload,basic,base,aggregate_seconds)
    if result is None:
        result=_optimize_p0_kits_previous(payload,time_limit=time_limit,relative_gap=relative_gap,clean=basic,p1=base)
    elif not result.get('certified') and seconds-aggregate_seconds>=5:
        other=_optimize_p0_kits_previous(payload,time_limit=seconds-aggregate_seconds,relative_gap=0.0,clean=basic,p1=base)
        if other.get('feasible'):
            lower=max(float(result.get('etaLowerBound') or 0),float(other.get('etaLowerBound') or 0))
            result=min((result,other),key=lambda v:v['f1Feasible'])
            upper=float(result['etaUpperBound'])
            if lower>upper+1e-6:raise KitInputError('整数配分の上下界が一致しません。')
            lower=min(lower,upper)
            result.update(etaLowerBound=lower,etaRangeGap=max(0.,upper-lower),etaBoundRelativePercent=100*max(0.,upper-lower)/max(upper,1e-9),timeLimitSec=seconds)
    if result.get('feasible'):
        # Use an actual primal/dual equality, not the configured relative MIP gap.
        upper=float(result['etaUpperBound']);lower=float(result.get('etaLowerBound') or 0)
        exact=abs(upper-lower)<=1e-7
        result.update(certified=exact,etaStar=upper if exact else None,etaBoundStatus='整数配分の上下界が一致' if exact else '整数配分の最適性は未証明')
    result.update(p0InputSignature=p0_problem_signature(payload,clean=original),scope='rev32-route-free-dispatch',maxRoundMinutes=original.get('maxRoundMinutes'),maxTotalMinutes=original.get('maxTotalMinutes'),visitWindowsCount=len(original.get('visitWindows') or {}),limitations=['Rev32縮約P0：経路・作業時間制約はP2で検証','吹田市の拠点別在庫・車両割当を追加','時間制限内の実行可能上界は最適値の証明ではない'])
    return result

# Rev32 reduced P0: first solve integer shelter totals, then explicitly prove
# that the optimal total vector can be dispatched with the original fleet.
# If dispatch fails, retain the full assignment MILP, not the relaxation.
def _aggregate_dispatch(payload,c,p1,seconds):
    from small_exact import Model
    from p2_kit_optimizer import build_route_plan,time_matrix,validate_plan
    import time
    rows=c['rows'];K=len(rows);a=c['a'];rho=c['rho'];mn=c['delta'];R=c['rounds'];fleet=c['fleet'];active=[i for i,r in enumerate(rows) if r['remaining']>=mn and r['demand']>0]
    if not active:return None
    # With fixed-depot vehicles, aggregate capacity must respect each hub.
    budget=min(c['available'],R*sum(v['capacityKits'] for v in fleet))
    if c.get('hubStockKits') is not None:
        budget=min(budget,sum(min(c['hubStockKits'][h],R*sum(v['capacityKits'] for v in fleet if v['hub']==h)) for h in (0,1)))
    lo=[mn if i in active and not r['visited'] else 0 for i,r in enumerate(rows)]
    hi=[min(r['remaining'],R*max(v['capacityKits'] for v in fleet)) if i in active else 0 for i,r in enumerate(rows)]
    if sum(lo)>budget:return None
    m=Model();x=m.var((K,),lo=lo,hi=hi,integer=True);th=m.var((1,),lo=-np.inf)
    m.row(x,np.ones(K),hi=budget)
    slope=np.array([weight(r,a)/r['demand'] if r['demand']>0 else 0 for r in rows]);g0=np.array([weight(r,a)*(aspiration(r,a)-r['stock']/r['demand']) if r['demand'] else 0 for r in rows])
    for i in active:m.row([x[i],th[0]],[-slope[i],-1],hi=-g0[i])
    f=m.vector(x,-rho*slope);f[th]=1
    sol=m.solve(f,time.monotonic()+seconds)
    from kit_planning import round_integer_p1
    vectors=[np.rint(sol.x[x]).astype(int).tolist()] if sol.x is not None else []
    try:vectors.append(round_integer_p1(c,p1))
    except (KitInputError,ValueError,AssertionError):pass
    valid=[]
    for q0 in vectors:
        try:
            routes,_,_,actual=build_route_plan(c,q0,time_matrix(rows));validate_plan(c,routes,actual)
        except (KitInputError,ValueError):continue
        if actual!=q0:continue
        valid.append((f1_score(rows,q0,a,rho,mn),q0,routes))
    if not valid:return None
    score,q,routes=min(valid,key=lambda z:(z[0],-sum(z[1])))
    assignment=[dict(round=r+1,truck=rt['truck'],visits=[dict(index=i,kits=rt['quantities'][i]) for i in rt['stops']],loadKits=rt['load'],vehicleType=rt['vehicleType'],capacityKits=rt['capacityKits']) for r,wave in enumerate(routes) for rt in wave if rt['load']]
    eta=max(0.,score-p1['f1']);dual=getattr(sol,'mip_dual_bound',None);lower=max(0.,float(dual)+rho*sum(g0)-p1['f1']) if dual is not None and math.isfinite(float(dual)) else 0.
    if lower>eta+1e-6:raise KitInputError('整数配分下界と上界の逆転')
    cert=bool(abs(eta-lower)<=1e-7)
    # Match all fields used by the existing operator UI.
    out=dict(model=P0_MODEL_NAME,scope='rev32-route-free-dispatch',status='optimal_aggregate_and_dispatch_witness' if cert else 'verified_dispatch_incumbent',feasible=True,certified=cert,etaStar=eta if cert else None,etaUpperBound=eta,etaLowerBound=min(eta,lower),etaRangeGap=max(0.,eta-lower),etaBoundRelativePercent=100*max(0.,eta-lower)/max(eta,1e-9),etaBoundStatus='整数配分の上下界が一致' if cert else '整数配分の最適性は未証明',etaLowerSource='整数配分MILPの双対下界',f1Star=p1['f1'],f1Feasible=score,assignment=assignment,plannedAdditions=q,totalKits=sum(q),solverStatus=int(sol.status),mipRelativeGap=float(sol.mip_gap) if getattr(sol,'mip_gap',None) is not None else None,vehicleCapacityKits=max(v['capacityKits'] for v in fleet),fleet=fleet,truckCount=c['trucks'],maxRounds=R,deltaKits=mn,availableKits=c['available'],requiredMinimumKits=sum(lo),mandatoryCount=sum(v>0 for v in lo),activeCount=len(active),totalPossibleVisitSlots=R*sum(v['capacityKits']//mn for v in fleet),vehiclesUsed=len(assignment),timeLimitSec=float(payload.get('p0TimeLimitSec',60)),mipGapPercent=float(payload.get('p0MipGapPercent',.2)),minDeliveryKg=float(payload.get('p0MinimumKg',mn*KIT_KG)),effectiveMinKg=mn*KIT_KG,reason='車両別割当を確認。経路条件はP2で検証。最適性は上下界で判定。',hubStockKits=c.get('hubStockKits'),loadingParallel=c['loadingParallel'],candidateSamples=[],sampleCount=0,etaRelaxedIsProofOfP2Route=False,p0AlgorithmRevision=P0_ALGORITHM_REVISION)
    out['candidateSamples']=_sample_allocations(c,out);out['sampleCount']=len(out['candidateSamples']);out['sampleEtaMin']=min(v['eta'] for v in out['candidateSamples']);out['sampleEtaMax']=max(v['eta'] for v in out['candidateSamples'])
    return out
