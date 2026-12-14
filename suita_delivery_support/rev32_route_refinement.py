"""Rev32 F2 epsilon / F3 optimization with fixed visit skeleton.
Integer quantities are reoptimized; no claim of global routing optimality.
Uses the same min delivery, stock, truck, F1 and round constraints as P2.
Actual time windows and full route feasibility are checked by the caller.
"""
import copy, math, time
import numpy as np
from small_exact import Model
from rev32_metrics import target,weight

def refine(clean,bundle,required,f1cap,f2cap,route_drive,handling,seconds=2.0):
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
    sol=m.solve(obj,time.monotonic()+seconds)
    if sol.x is None:return None
    out=copy.deepcopy(waves);add=[0]*K
    for j,(r,t,i) in enumerate(visits):
        v=int(round(sol.x[q[j]]));out[r][t]['quantities'][i]=v;add[i]+=v
    for wave in out:
        for rt in wave:rt['load']=sum(rt['quantities'].values())
    return out,mat,counts,add


def allocation_search(clean,mat,total,f1cap,seconds=3.):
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
        obj=np.zeros(len(m.lb));obj[e]=R;obj[M]=R-1
        # Marginal cost per possible visit: travel to nearest depot and handling.
        # This is only for diversified seeds; F2 is always recomputed on routes.
        proxy=np.zeros(len(m.lb));proxy[y]=[handling(mat)[1]+min(mat[h][i+2]+mat[i+2][h] for h in (0,1)) for i in range(K)]
        return m,x,obj,proxy
    # Continuous relaxation: provable lower bound for the fixed F1 cap & B.
    lb=None;seeds=[]
    try:
        m,x,obj,proxy=create(R,False);sol=m.solve(obj,time.monotonic()+seconds)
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
                sol=m.solve(goal,time.monotonic()+seconds)
                if sol.x is None:continue
                q=np.rint(sol.x[x]).astype(int).tolist()
                if sum(q)!=total or any(v<0 or v>hi[i] or (0<v<mn) or v<lo[i] for i,v in enumerate(q)):continue
                from kit_planning import f1_score
                if f1_score(rows,q,a,rho,mn)>f1cap+1e-7:continue
                if q not in [z[1] for z in seeds]:seeds.append((horizon,q))
        except (ValueError,TimeoutError):continue
    return lb,seeds
