"""Rev32 F2 epsilon / F3 optimization with fixed visit skeleton.
Integer quantities are reoptimized; no claim of global routing optimality.
Uses the same min delivery, stock, truck, F1 and round constraints as P2.
Actual time windows and full route feasibility are checked by the caller.
"""
import copy, math, time
import numpy as np
from small_exact import Model
from rev32_metrics import target,weight

def refine(clean,bundle,required,f1cap,f2cap,route_drive,handling,seconds=1.5):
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
    m.row(q,np.ones(len(q)),lo=required,hi=clean['available'])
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
