"""Rev32 F2 epsilon / F3 optimization with fixed visit skeleton.
Integer quantities are reoptimized; no claim of global routing optimality.
Uses the same min delivery, stock, truck, F1 and round constraints as P2.
Actual time windows and full route feasibility are checked by the caller.
"""
import copy, math, time
import numpy as np
from small_exact import Model
from rev32_metrics import target,weight
from allocation_fairness import gaps, add_model_limits

def refine(clean,bundle,required,f1cap,f2cap,route_drive,handling,seconds=None, *, f3cap=None, objective="F3"):
    waves,mat,counts,actual=bundle;rows=clean['rows'];R=len(waves);K=len(rows)
    loading,prep,unload=handling(mat);m=Model();active=[i for i,row in enumerate(rows) if row['remaining']>=clean['delta'] and row['demand']>0]
    visits=[]
    for r,wave in enumerate(waves):
        for t,rt in enumerate(wave):
            for i in rt['stops']:visits.append((r,t,i))
    if not visits:return None
    q=m.var((len(visits),),lo=clean['delta'],hi=[min(rows[i]['remaining'],clean['fleet'][t]['capacityKits']) for r,t,i in visits],integer=True)
    H=m.var((R,),hi=clean.get('maxRoundMinutes') or math.inf)
    e=m.var((R,K),hi=math.inf);M=m.var((max(0,R-1),),hi=math.inf)
    by_i=[[j for j,(_,_,k) in enumerate(visits) if i==k] for i in range(K)]
    m.row(q,np.ones(len(q)),lo=required,hi=required)
    if clean.get('hubStockKits') is not None:
        for h in (0,1):
            ids=[j for j,(r,t,i) in enumerate(visits) if waves[r][t]['hub']==h]
            if ids:m.row(q[ids],np.ones(len(ids)),hi=clean['hubStockKits'][h])
    for i,row in enumerate(rows):
        ids=by_i[i]
        if ids:m.row(q[ids],np.ones(len(ids)),hi=row['remaining'])
        for r in range(R):
            sofar=[j for j in ids if visits[j][0]<=r]
            if i in active:
                m.row(np.r_[q[sofar],e[r,i]],np.r_[np.full(len(sofar),1/row['demand']),1.],lo=target(row,clean['a'])-row['stock']/row['demand'])
                if r<R-1:m.row([e[r,i],M[r]],[row['urgency']*weight(row,clean['a']),-1],hi=0.)
            else:m.ub[e[r,i]]=0.
    add_model_limits(m,[[[int(q[j]) for j in by_i[i] if visits[j][0]==r] for r in range(R)] for i in range(K)],gaps(rows),[row['remaining'] for row in rows],required)
    rho=clean['rho'];a=clean['a'];const=rho*sum(weight(row,a)*(target(row,a)-row['stock']/row['demand']) for row in rows if row['demand']>0)
    base=np.array([-rho*weight(rows[i],a)/rows[i]['demand'] for _,_,i in visits])
    for i in active:
        row=rows[i];coef=base.copy();coef[by_i[i]]-=weight(row,a)/row['demand']
        m.row(q,coef,hi=f1cap-const-weight(row,a)*(target(row,a)-row['stock']/row['demand']))
    for r,wave in enumerate(waves):
        live=[rt for rt in wave if rt['stops']];load_waves=max((math.ceil(sum(rt['hub']==h for rt in live)/clean['loadingParallel'][h]) for h in (0,1)),default=0)
        for t,rt in enumerate(wave):
            ids=[j for j,(rr,tt,_) in enumerate(visits) if rr==r and tt==t]
            if not ids:continue
            m.row(q[ids],np.ones(len(ids)),hi=rt['capacityKits'])
            from p2_kit_optimizer import stop_count
            fixed=loading*load_waves+prep*stop_count(rt['stops'],mat)+route_drive(rt['stops'],rt['hub'],mat)
            m.row(np.r_[q[ids],H[r]],np.r_[np.full(len(ids),unload),-1.],hi=-fixed)
    cap=min(f2cap,clean.get('maxTotalMinutes') or math.inf)
    m.row(H,np.ones(R),hi=cap+1e-7)
    obj=np.zeros(len(m.lb));obj[M]=1.;obj[e[-1]]=np.array([R*weight(row,a) if i in active else 0. for i,row in enumerate(rows)])
    if f3cap is not None:
        ids=np.flatnonzero(obj);m.row(ids,obj[ids],hi=f3cap+1e-7)
    if objective=="F2":
        obj=np.zeros(len(m.lb));obj[H]=1.
    elif objective=="F3s":
        obj=np.zeros(len(m.lb));obj[e[:-1]]=np.array([[row['urgency']*weight(row,a) if i in active else 0. for i,row in enumerate(rows)] for _ in range(R-1)])
    sol=m.solve(obj,float("inf"))
    if sol.x is None:return None
    out=copy.deepcopy(waves);add=[0]*K
    for j,(r,t,i) in enumerate(visits):
        v=int(round(sol.x[q[j]]));out[r][t]['quantities'][i]=v;add[i]+=v
    for wave in out:
        for rt in wave:rt['load']=sum(rt['quantities'].values())
    return out,mat,counts,add


def allocation_search(clean,mat,total,f1cap,seconds=None):
    """Relaxed terminal shortage lower bound and independent route seeds.

    All intermediate shortages are >= terminal shortages. Thus (R-1)*max
    weighted terminal shortage + R*sum terminal shortage is a valid lower
    bound for F3. Optimize integer totals independently of existing visits;
    candidate routing must subsequently check all original constraints.
    The visit-cost objective is a seed proxy, never reported as true F2.
    """
    from scipy.optimize import linprog
    from scipy.sparse import coo_matrix
    from p2_kit_optimizer import handling
    rows=clean['rows'];K=len(rows);R=clean['rounds'];a=clean['a'];rho=clean['rho'];mn=clean['delta']
    active=[i for i,r in enumerate(rows) if r['remaining']>=mn and r['demand']>0]
    w=np.array([weight(r,a) if r['demand']>0 else 0. for r in rows]);g0=np.array([w[i]*(target(r,a)-r['stock']/r['demand']) if r['demand']>0 else 0. for i,r in enumerate(rows)])
    slope=np.array([w[i]/r['demand'] if r['demand']>0 else 0. for i,r in enumerate(rows)])
    lo=np.array([mn if i in active and not r['visited'] else 0 for i,r in enumerate(rows)])
    hi=np.array([min(r['remaining'],R*max(v['capacityKits'] for v in clean['fleet'])) if i in active else 0 for i,r in enumerate(rows)])
    def create(horizon,integer):
        m=Model();high=np.minimum(hi,horizon*max(v['capacityKits'] for v in clean['fleet']));x=m.var((K,),lo=lo,hi=high,integer=integer);y=m.var((K,),lo=(lo>0).astype(int),hi=(high>0).astype(int),integer=integer);e=m.var((K,),hi=np.where(np.isin(np.arange(K),active),np.inf,0));M=m.var((1,));m.row(x,np.ones(K),total,total)
        for i in range(K):
            m.row([x[i],y[i]],[1,-high[i]],hi=0);m.row([x[i],y[i]],[-1,mn],hi=0)
        for i in active:
            c=-rho*slope.copy();c[i]-=slope[i];m.row(x,c,hi=f1cap-rho*sum(g0)-g0[i]);m.row([x[i],e[i]],[-slope[i],-1],hi=-g0[i]);m.row([e[i],M[0]],[rows[i]['urgency'],-1],hi=0)
        add_model_limits(m,[[[int(x[i])]] for i in range(K)],gaps(rows),high,total,integer=integer)
        obj=np.zeros(len(m.lb));obj[e]=R;obj[M]=R-1
        # Marginal cost per possible visit: travel to nearest depot and handling.
        # This is only for diversified seeds; F2 is always recomputed on routes.
        proxy=np.zeros(len(m.lb));proxy[y]=[handling(mat)[1]+min(mat[h][i+2]+mat[i+2][h] for h in (0,1)) for i in range(K)]
        return m,x,obj,proxy
    # Continuous relaxation: provable lower bound for the fixed F1 cap & B.
    lb=None;seeds=[]
    try:
        m,x,obj,proxy=create(R,False);sol=m.solve(obj,float("inf"))
        if sol.status==0:lb=max(0.,float(sol.fun))
    except (ValueError,TimeoutError):pass
    # Allow the original horizon as well as the minimum feasible number of waves.
    minwaves=max(1,math.ceil(total/sum(v['capacityKits'] for v in clean['fleet'])))
    if clean.get('hubStockKits') is not None and all('hub' in v for v in clean['fleet']):
        # A one-wave seed can use at most the available load and stock at each depot.
        while minwaves<R and sum(min(clean['hubStockKits'][h],minwaves*sum(v['capacityKits'] for v in clean['fleet'] if v['hub']==h)) for h in (0,1))<total:minwaves+=1
    for horizon in sorted(set([minwaves,min(R,minwaves+1),R])):
        try:
            m,x,obj,proxy=create(horizon,True)
            # Independent F3-oriented and compact-visit allocation searches.
            for goal in (obj,proxy):
                sol=m.solve(goal,float("inf"))
                if sol.x is None:continue
                q=np.rint(sol.x[x]).astype(int).tolist()
                if sum(q)!=total or any(v<0 or v>hi[i] or (0<v<mn) or v<lo[i] for i,v in enumerate(q)):continue
                from kit_planning import f1_score
                if f1_score(rows,q,a,rho,mn)>f1cap+1e-7:continue
                if q not in [z[1] for z in seeds]:seeds.append((horizon,q))
        except (ValueError,TimeoutError):continue
    return lb,seeds


def adaptive_sweep(clean,within,candidates,total,cap,route_drive,handling,check,seconds=None):
    """Actual repeated constrained optimization, restricted to route skeletons.

    F3 under F2 <= epsilon, then F2 under F3 <= incumbent; next epsilon is
    strictly lower. Multiple skeletons and endpoint/midpoint caps are searched.
    A cap not solved within the budget is NOT evidence of infeasibility.
    """
    stats=dict(attempts=0,accepted=0,caps=[],complete=False,scope='restricted-skeletons')
    if not within:return stats
    deadline=float("inf")
    from kit_planning import KitInputError
    from rev32_metrics import epsilon_front,representative_key
    def skeleton(q):
        return tuple(tuple((rt['hub'],tuple(rt['stops'])) for rt in w) for w in q['bundle'][0])
    def distinct(pool):
        seen=set();out=[]
        for q in pool:
            k=skeleton(q)
            if k not in seen:seen.add(k);out.append(q)
        return out
    def run(seed,limit,f3cap=None,objective='F3'):
        remaining=deadline-time.monotonic()
        if remaining<.2:return None
        stats['attempts']+=1
        try:
            b=refine(clean,seed['bundle'],total,cap-1e-7,limit,route_drive,handling,
                     seconds=None,f3cap=f3cap,objective=objective)
            if b is None:return None
            q=check(clean,'adaptive-epsilon-'+objective,b)
            if q['f1']>cap or sum(b[3])!=total or q['f2']>limit+1e-5 or (f3cap is not None and q['f3']>f3cap+1e-5):return None
            within.append(q);candidates.append(q);stats['accepted']+=1;return q
        except (ValueError,TimeoutError,KitInputError):return None
    front=epsilon_front(within);fast=front[0]['f2'];early=front[-1]['f2']
    upper=min(clean.get('maxTotalMinutes') or fast+180,max(early,fast+45))
    pending=[upper,fast+15,min(upper,fast+30),fast+5,fast]
    done=set()
    while pending and time.monotonic()<deadline-.2 and len(done)<12:
        limit=float(pending.pop(0));k=round(limit,4)
        if k in done or limit<fast-1e-5:continue
        done.add(k);stats['caps'].append(round(limit,4))
        eligible=[q for q in within if q['f2']<=limit+1e-7]
        # F3-focused and faster skeletons, plus the early endpoint even if its
        # original allocation is too slow (the MILP may redistribute it).
        ranked=distinct(sorted(eligible,key=lambda q:(q['f3'],q['f2'],representative_key(q)))[:12]+sorted(within,key=lambda q:(q['f2'],q['f3']))[:12]+sorted(within,key=lambda q:(q['f3'],q['f2']))[:12])
        found=[q for q in (run(seed,limit) for seed in ranked[:3]) if q is not None]
        pool=eligible+found
        if not pool:continue
        best=min(pool,key=lambda q:(q['f3'],q['f2'],representative_key(q)))
        improved=run(best,limit,best['f3'],'F2')
        if improved is not None and (improved['f3'],improved['f2'])<(best['f3'],best['f2']):best=improved
        if best['f2']>fast+.01:pending.append(best['f2']-.01)
        current=epsilon_front(within);fast=current[0]['f2']
        if len(current)>1:
            pending.extend((a['f2']+b['f2'])/2 for a,b in zip(current,current[1:]) if b['f2']-a['f2']>.02)
    return stats


def joint_route_sweep(clean,within,candidates,total,cap,route_drive,handling,check,seconds=None,max_skeletons=10):
    """Restricted route-column MILP, mirroring Rev32 p2_model.m.

    Select at most one actual ordered route per vehicle and round AND its
    integer delivery quantities jointly. Unlike fixed-skeleton refinement,
    route choices may be mixed across complete candidate plans. Route-column
    generation is heuristic, so no global Pareto certificate is returned.
    """
    from kit_planning import KitInputError
    from rev32_metrics import epsilon_front,representative_key
    from p2_kit_optimizer import stop_count
    stats=dict(attempts=0,accepted=0,columns=0,caps=[],complete=False)
    if not within:return stats
    deadline=float("inf")
    rows=clean['rows'];K=len(rows);R=clean['rounds'];T=clean['trucks'];a=clean['a'];rho=clean['rho'];mn=clean['delta']
    active=[i for i,row in enumerate(rows) if row['remaining']>=mn and row['demand']>0]
    front=epsilon_front(within)
    # Keep route sets from diverse feasible endpoints, not only the winner.
    def used_rounds(q):return sum(any(rt['load'] for rt in w) for w in q['bundle'][0])
    diverse=[]
    for nr in sorted({used_rounds(q) for q in within}):
        group=[q for q in within if used_rounds(q)==nr]
        diverse.extend([min(group,key=lambda q:(q['f2'],q['f3'])),min(group,key=lambda q:(q['f3'],q['f2']))])
    # Interleave time and shortage endpoints so a tight column budget does not
    # fill entirely with almost-identical fast routes.
    fast_rank=sorted(within,key=lambda q:(q['f2'],q['f3']))[:max_skeletons]
    early_rank=sorted(within,key=lambda q:(q['f3'],q['f2']))[:max_skeletons]
    ranked=front+diverse+[q for pair in zip(fast_rank,early_rank) for q in pair]
    skeletons=[];seen=set()
    for q in ranked:
        key=tuple(tuple((rt['hub'],tuple(rt['stops'])) for rt in w) for w in q['bundle'][0])
        if key not in seen:seen.add(key);skeletons.append(q)
        if len(skeletons)>=max_skeletons:break
    seed=skeletons[0];waves,mat,counts,_=seed['bundle'];loading,prep,unload=handling(mat)
    cols=[];unique=set()
    for z in skeletons:
        for r,w in enumerate(z['bundle'][0]):
            for t,rt in enumerate(w):
                ids=tuple(rt['stops']);key=(r,t,rt['hub'],ids)
                if not ids or key in unique:continue
                unique.add(key);cols.append((r,t,rt,ids))
    stats['columns']=len(cols)
    if not cols:return stats
    m=Model();y=m.var((len(cols),),hi=1,integer=True);u=m.var((R,),hi=1,integer=True);m.lb[u[0]]=1
    L=m.var((R,),hi=T,integer=True);H=m.var((R,),hi=clean.get('maxRoundMinutes') or math.inf)
    e=m.var((R,K));M=m.var((max(0,R-1),))
    qs=[];by_i=[[] for _ in rows];by_r=[[] for _ in range(R)];by_slot={};by_h=[[],[]];by_ri={}
    for j,(r,t,rt,ids) in enumerate(cols):
        q=m.var((len(ids),),hi=[min(rows[i]['remaining'],rt['capacityKits']) for i in ids],integer=True);qs.append(q)
        by_r[r].append(j);by_slot.setdefault((r,t),[]).append(j)
        by_h[rt['hub']].extend(q.tolist())
        m.row(np.r_[q,y[j]],np.r_[np.ones(len(q)),-rt['capacityKits']],hi=0)
        for k,i in enumerate(ids):
            m.row([q[k],y[j]],[-1,mn],hi=0)
            by_i[i].append((r,int(q[k])));by_ri.setdefault((r,i),[]).append(j)
    allq=np.concatenate(qs);m.row(allq,np.ones(len(allq)),total,total)
    for h in (0,1):
        if clean.get('hubStockKits') is not None and by_h[h]:m.row(by_h[h],np.ones(len(by_h[h])),hi=clean['hubStockKits'][h])
    for (r,t),js in by_slot.items():
        m.row(y[js],np.ones(len(js)),hi=1)
        fixed=[prep*stop_count(cols[j][3],mat)+route_drive(cols[j][3],cols[j][2]['hub'],mat) for j in js]
        q=np.concatenate([qs[j] for j in js]);m.row(np.r_[y[js],q,L[r],H[r]],np.r_[fixed,np.full(len(q),unload),loading,-1],hi=0)
    for r,js in enumerate(by_r):
        m.row(np.r_[y[js],u[r]],np.r_[np.ones(len(js)),-1],lo=0)
        m.row(np.r_[y[js],u[r]],np.r_[np.ones(len(js)),-T],hi=0)
        for h in (0,1):
            hs=[j for j in js if cols[j][2]['hub']==h]
            m.row(np.r_[y[hs],L[r]],np.r_[np.ones(len(hs)),-clean['loadingParallel'][h]],hi=0)
        if r:m.row([u[r],u[r-1]],[1,-1],hi=0)
    for js in by_ri.values():m.row(y[js],np.ones(len(js)),hi=1)
    add_model_limits(m,[[[q for rr,q in by_i[i] if rr==r] for r in range(R)] for i in range(K)],gaps(rows),[row['remaining'] for row in rows],total)
    g0=np.array([weight(row,a)*(target(row,a)-row['stock']/row['demand']) if row['demand']>0 else 0 for row in rows]);slope=np.array([weight(row,a)/row['demand'] if row['demand']>0 else 0 for row in rows]);base=np.zeros(len(m.lb))
    for i,row in enumerate(rows):
        ids=[q for _,q in by_i[i]];base[ids]=-rho*slope[i]
        if ids:m.row(ids,np.ones(len(ids)),lo=mn if i in active and not row['visited'] else 0,hi=row['remaining'])
        elif i in active and not row['visited']:return stats
        for r in range(R):
            ids=[q for rr,q in by_i[i] if rr<=r]
            if i in active:
                m.row(np.r_[np.array(ids,dtype=int),e[r,i]],np.r_[np.full(len(ids),slope[i]),1.],lo=g0[i])
                if r<R-1:m.row([e[r,i],M[r]],[row['urgency'],-1],hi=0)
            else:m.ub[e[r,i]]=0
    for i in active:
        coef=base.copy();coef[[q for _,q in by_i[i]]]-=slope[i];ix=np.flatnonzero(coef);m.row(ix,coef[ix],hi=cap-rho*sum(g0)-g0[i])
    if clean.get('maxTotalMinutes'):m.row(H,np.ones(R),hi=clean['maxTotalMinutes'])
    F2=m.vector(H,np.ones(R));F3=m.vector(M,np.ones(max(0,R-1)))+m.vector(e[-1],np.full(K,R));F3s=m.vector(e[:-1],np.tile([row['urgency'] for row in rows],R-1));trav=m.vector(y,[route_drive(ids,rt['hub'],mat) for r,t,rt,ids in cols])
    def bound(obj,val):
        ids=np.flatnonzero(obj);return (ids,obj[ids],-math.inf,val)
    def solve(obj,extra,tag,limit=3.):
        rem=deadline-time.monotonic()
        if rem<.15:return None
        stats['attempts']+=1
        try:sol=m.solve(obj,float("inf"),extra=extra)
        except (ValueError,TimeoutError):return None
        if sol.x is None:return None
        out=[[dict(rt,stops=[],quantities={},load=0) for rt in w] for w in waves];add=[0]*K
        for j,(r,t,rt,ids) in enumerate(cols):
            if sol.x[y[j]]<.5:continue
            qty={i:int(round(sol.x[q])) for i,q in zip(ids,qs[j])};out[r][t]=dict(rt,stops=list(ids),quantities=qty,load=sum(qty.values()))
            for i,v in qty.items():add[i]+=v
        try:q=check(clean,'joint-route-epsilon-'+tag,(out,mat,counts,add))
        except KitInputError:return None
        if q['f1']>cap+1e-8 or sum(add)!=total:return None
        within.append(q);candidates.append(q);stats['accepted']+=1
        return q
    # Independently find fast endpoint; sweep F3 at decreasing F2 caps and
    # perform the second lexicographic F2 solve at each accepted shortage.
    solve(F2,[],'F2',5.)
    slow=solve(F3,[],'F3',6.);front=epsilon_front(within);fast=front[0]['f2']
    upper=slow['f2'] if slow else max(front[-1]['f2'],fast+30)
    maxcap=clean.get('maxTotalMinutes') or fast+180
    queue=[min(maxcap,upper),min(maxcap,fast+15),min(maxcap,fast+5),fast,min(maxcap,fast+30),min(maxcap,fast+60)];used=set()
    while queue and deadline-time.monotonic()>.2 and len(used)<8:
        eps=float(queue.pop(0));key=round(eps,4)
        if key in used or eps<fast-1e-5:continue
        used.add(key);stats['caps'].append(key);b=[bound(F2,eps+1e-7)]
        q=solve(F3,b,'F3')
        if q is None or q['f2']>eps+1e-5:continue
        z=solve(F2,b+[bound(F3,q['f3']+1e-7)],'F2')
        if z is not None and z['f2']<=eps+1e-5 and z['f3']<=q['f3']+1e-5:q=z
        # Rev32 secondary F3Sigma and travel stages; D/rotation evaluated on actual plans.
        bb=b+[bound(F3,q['f3']+1e-7),bound(F2,q['f2']+1e-7)]
        zz=solve(F3s,bb,'F3s',1.5)
        if zz is not None and zz['f3']<=q['f3']+1e-5 and zz['f2']<=q['f2']+1e-5:
            solve(trav,bb+[bound(F3s,zz['f3s']+1e-7)],'travel',1.5)
        if q['f2']>fast+.01:queue.insert(0,q['f2']-.01)
        front=epsilon_front(within);fast=front[0]['f2']
        queue.extend((x['f2']+z['f2'])/2 for x,z in zip(front,front[1:]) if z['f2']-x['f2']>.02)
    return stats
