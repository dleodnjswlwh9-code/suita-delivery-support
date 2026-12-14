"""Small grid example: independent rev32 MILP, not the city route heuristic.
All quantities are boxes. F1/F3 definitions are from rev32_f1/evaluate_plan.
F2 keeps continuous minute units, matching rev32_trip_times. Strictly better F3
is enumerated by epsilon constraints; completeness is asserted only after proof.
"""
from itertools import combinations, permutations
from math import inf
import time
import numpy as np
from scipy.optimize import milp,linprog,Bounds,LinearConstraint
from scipy.sparse import coo_matrix

class Model:
    def __init__(self): self.lb=[];self.ub=[];self.int=[];self.rows=[]
    def var(self,shape,lo=0,hi=inf,integer=False):
        size=int(np.prod(shape));idx=np.arange(len(self.lb),len(self.lb)+size).reshape(shape)
        self.lb+=np.broadcast_to(lo,shape).ravel().tolist();self.ub+=np.broadcast_to(hi,shape).ravel().tolist();self.int += [int(integer)]*size;return idx
    def row(self,ids,coefs,lo=-inf,hi=inf): self.rows.append((np.asarray(ids).ravel(),np.asarray(coefs,float).ravel(),lo,hi))
    def solve(self,obj,deadline,extra=()):
        rows=self.rows+list(extra);ri=[];ci=[];v=[];lb=[];ub=[]
        for j,(ix,w,l,u) in enumerate(rows):ri.extend([j]*len(ix));ci.extend(ix);v.extend(w);lb.append(l);ub.append(u)
        A=coo_matrix((v,(ri,ci)),shape=(len(rows),len(self.lb))).tocsc()
        rem=deadline-time.monotonic()
        if rem<=0:raise TimeoutError('小規模厳密探索の時間上限に達しました。')
        return milp(obj,integrality=self.int,bounds=Bounds(self.lb,self.ub),constraints=LinearConstraint(A,lb,ub),options={'time_limit':rem,'mip_rel_gap':0.0})
    def vector(self,ids,w):
        a=np.zeros(len(self.lb));a[np.asarray(ids).ravel()]=np.asarray(w).ravel();return a

def solve_exact(s,seconds=100):
    deadline=time.monotonic()+seconds
    rows=s['shelters'];K=len(rows);L=s['rounds'];h=s['round'];C=s.get('vehicleCapacities',[s['hubs'][0]['vehicles'][0]['capacity']]*2);stock=s['hubs'][0]['stock'];mn=s['minVisit'];a=np.asarray(s.get('targets',[s['target']]*K),dtype=float);sigma_stop=float(s.get('sigmaStop',5));rho=float(s.get('rho',.0001));keep=s.get('keep',True)
    d=np.array([r['demand'] for r in rows],float);recv=np.array([r['received'] for r in rows],float);g=np.array([r['gamma'] for r in rows]);w=1/(1-a);slope=w/d;g0=w*(a-recv/d);active=d-recv>=mn;required=active&(recv==0);lo=mn*required.astype(int);hi=np.where(active,np.minimum(d-recv,L*max(C)),0).astype(int)
    if not active.any() or stock<mn or max(C)<mn:raise ValueError('追加配送可能な避難所・在庫・車両がありません。')
    def f1(x):
        y=g0-slope*x;return float(max(y[active])+rho*sum(y))
    A=np.column_stack((-np.diag(slope)[active],-np.ones(active.sum())));A=np.vstack([A,np.r_[np.ones(K),0]])
    # rev32_prepare.m + rev32_solve_p1.m:
    # P1 is continuous but retains aggregate dispatch feasibility: mandatory
    # first visits, shelter residual/remaining-round maximum, and total vehicle
    # carrying capacity across remaining rounds. Only box integrality, truck
    # assignment, and per-visit route choices are deferred to P0.
    B=min(stock,L*sum(C))
    lp=linprog(np.r_[-rho*slope,1],A_ub=A,b_ub=np.r_[-g0[active],B],
        bounds=list(zip(lo,hi))+[(None,None)],method='highs')
    if not lp.success:raise ValueError('必須訪問・在庫条件を満たす配分がありません。')
    tie=linprog(np.r_[np.zeros(K),1],A_ub=A,b_ub=np.r_[-g0[active],B],A_eq=[np.r_[-rho*slope,1]],b_eq=[lp.fun],bounds=list(zip(lo,hi))+[(None,None)],method="highs")
    if not tie.success:raise ValueError("P1 theta_ref の最適性を確認できません。")
    lp=tie
    def base_model(low,high,route=False):
        m=Model();n=m.var((L,2,K),hi=np.broadcast_to(np.minimum(high,max(C)),(L,2,K)),integer=True);y=m.var((L,2,K),hi=1,integer=True);u=m.var((L,),hi=1,integer=True);m.lb[u[0]]=1
        for k in range(K):m.row(n[:,:,k],np.ones((L,2)),low[k],high[k])
        m.row(n,np.ones_like(n),hi=stock)
        for j in range(L):
            for t in range(2):
                m.row(n[j,t],np.ones(K),hi=C[t])
                for k in range(K):
                    m.row([n[j,t,k],y[j,t,k]],[1,-min(high[k],C[t])],hi=0);m.row([n[j,t,k],y[j,t,k]],[-1,mn],hi=0);m.row([y[j,t,k],u[j]],[1,-1],hi=0)
            m.row(np.r_[y[j].ravel(),u[j]],np.r_[np.ones(2*K),-1],lo=0)
            for k in range(K):m.row(y[j,:,k],np.ones(2),hi=1)
            if C[0]==C[1]:m.row(n[j].ravel(),np.r_[np.ones(K),-np.ones(K)],lo=0) # interchangeable trucks only when equal capacity
            if j:m.row([u[j],u[j-1]],[1,-1],hi=0)
        return m,n,y,u
    def add_f1_cap(m,n,cap):
        for k in np.flatnonzero(active):
            coef=-rho*slope.copy();coef[k]-=slope[k]
            m.row(n,np.tile(coef,(L,2,1))*100000,hi=(cap-g0[k]-rho*sum(g0))*100000)
    def must(sol):
        if sol.status==2:raise ValueError('指定条件を満たす配送計画がありません。')
        if sol.status!=0:raise TimeoutError('厳密最適性を確認できませんでした。条件を小さくして再計算してください。')
        return sol.x
    # Aggregate integer relaxation first; if its optimum can be dispatched,
    # it is also optimal for the full allocation problem.
    agg=Model();v=agg.var((K,),lo=lo,hi=hi,integer=True);th=agg.var((1,),lo=-inf)
    agg.row(v,np.ones(K),hi=min(stock,L*sum(C)))
    for k in np.flatnonzero(active):agg.row([v[k],th[0]],[-slope[k],-1],hi=-g0[k])
    obj=agg.vector(v,-rho*slope);obj[th]=1
    x=must(agg.solve(obj,deadline));guess=np.rint(x[v]).astype(int)
    m,n,y,u=base_model(guess,guess);test=m.solve(np.zeros(len(m.lb)),deadline)
    if test.status==0:p0=guess
    else:
        m,n,y,u=base_model(lo,hi);th=m.var((1,),lo=-inf)
        for k in np.flatnonzero(active):m.row(np.r_[n[:,:,k].ravel(),th],np.r_[np.full(2*L,-slope[k]),-1],hi=-g0[k])
        obj=m.vector(n,np.tile(-rho*slope,(L,2,1)));obj[th]=1
        x=must(m.solve(obj,deadline));p0=np.rint(x[n]).astype(int).sum(axis=(0,1))
    f0=f1(p0);cap=f0+s['delta'];tol=1e-8
    if sum(p0)==min(stock,L*sum(C),int(sum(hi))):prime=p0.copy()
    else:
        m,n,y,u=base_model(lo,hi);add_f1_cap(m,n,cap+tol);x=must(m.solve(m.vector(n,-np.ones_like(n)),deadline));prime=np.rint(x[n]).astype(int).sum(axis=(0,1))
    total=int(sum(prime))
    # LP integer tightening of final allocation bounds, exactly as rev32_p2_bounds.
    coeff=[];rhs=[]
    for k in np.flatnonzero(active):
        v=-rho*slope.copy();v[k]-=slope[k];coeff.append(v);rhs.append(cap+tol-g0[k]-rho*sum(g0))
    coeff.append(np.ones(K));rhs.append(stock)
    if keep:coeff.append(-np.ones(K));rhs.append(-total)
    for k in range(K):
        z=np.eye(K)[k]; low=linprog(z,A_ub=coeff,b_ub=rhs,bounds=list(zip(lo,hi)),method='highs');high=linprog(-z,A_ub=coeff,b_ub=rhs,bounds=list(zip(lo,hi)),method='highs')
        if low.success and high.success:lo[k]=max(lo[k],int(np.ceil(low.fun-1e-6)));hi[k]=min(hi[k],int(np.floor(-high.fun+1e-6)))
    m,n,y,u=base_model(lo,hi);add_f1_cap(m,n,cap+tol)
    if keep:
        m.row(n,np.ones_like(n),total,total)
        allocs=[];overflow=False
        def collect(prefix,left):
            nonlocal overflow
            k=len(prefix)
            if overflow:return
            if k==K:
                if left==0 and f1(np.asarray(prefix))<=cap+tol:
                    allocs.append(prefix)
                    if len(allocs)>20000:overflow=True
                return
            for q in range(max(int(lo[k]),left-int(sum(hi[k+1:]))),min(int(hi[k]),left-int(sum(lo[k+1:])))+1):collect(prefix+[q],left-q)
        collect([],total)
        if not overflow and allocs:
            lam=m.var((len(allocs),),hi=1,integer=True)
            m.row(lam,np.ones(len(allocs)),1,1)
            for k in range(K):m.row(np.r_[n[:,:,k].ravel(),lam],np.r_[np.ones(2*L),-np.asarray(allocs)[:,k]],0,0)
    xy=[(0,0)]+[(r['x'],r['y']) for r in rows]
    table=s.get('travel')
    dist=(lambda i,j:table[i][j]) if table else (lambda i,j:2*(abs(xy[i][0]-xy[j][0])+abs(xy[i][1]-xy[j][1])))
    sigma=s.get('sigma0',5);unload=s.get('beta',.1)*s.get('boxUnits',5)
    tours=[((),0)]
    for size in range(1,min(K,max(C)//mn)+1):
        for subset in combinations([k+1 for k in range(K) if hi[k]>0],size):
            best=min(permutations(subset),key=lambda p:sum(dist(i,j) for i,j in zip((0,)+p,p+(0,))))
            tours.append((best,sum(dist(i,j) for i,j in zip((0,)+best,best+(0,)))))
    z=m.var((L,2,len(tours)),hi=1,integer=True);H=m.var((L,),hi=inf,integer=False);e=m.var((L,K),hi=np.tile(np.where(active,a,0),(L,1)));M=m.var((max(0,L-1),),hi=inf)
    for j in range(L):
        for t in range(2):
            m.row(z[j,t],np.ones(len(tours)),1,1)
            for k in range(K):
                hit=[i for i,(p,_) in enumerate(tours) if k+1 in p];m.row(np.r_[z[j,t,hit],y[j,t,k]],np.r_[np.ones(len(hit)),-1],0,0)
            m.row(np.r_[z[j,t],n[j,t],H[j]],np.r_[[v+sigma+sigma_stop*len(p) if p else 0. for p,v in tours],np.full(K,unload),-1.],hi=0)
        for k in np.flatnonzero(active):
            m.row(np.r_[n[:j+1,:,k].ravel(),e[j,k]],np.r_[np.full(2*(j+1),-1/d[k]),-1],hi=recv[k]/d[k]-a[k])
            if j<L-1:m.row([e[j,k],M[j]],[w[k]*g[k],-1],hi=0)
    if C[0]==C[1]:
        for j in range(L):m.row([z[j,0,0],z[j,1,0]],[1,-1],hi=0)
    tour_options={frozenset(p):[o for o in permutations(p) if abs(sum(dist(i,j) for i,j in zip((0,)+o,o+(0,)))-v)<1e-8] for p,v in tours}
    f2=m.vector(H,np.ones(L))
    f3=np.zeros(len(m.lb));f3[M]=1;f3[e[-1]]=L*w

    # Secondary Rev32 objectives: shortage sum then total driving time.
    f3s=np.zeros(len(m.lb));f3s[e[:-1]]=np.tile(w*g,(L-1,1))
    travel=m.vector(z,np.broadcast_to([v for p,v in tours],z.shape))
    # F3 lattice: all inputs are rational decimal values; a safe strict step for standard examples.
    from fractions import Fraction
    from math import lcm
    denominators=[]
    for k in np.flatnonzero(active):
        weight=Fraction(str(float(g[k])))/(1-Fraction(str(float(a[k]))));denominators.extend([(weight/Fraction(int(d[k]))).denominator,(weight*Fraction(str(float(a[k])))).denominator, ((1/(1-Fraction(str(float(a[k])))))/Fraction(int(d[k]))).denominator])
    den=lcm(*denominators) if denominators else 1
    step=1/den;strict=max(step/2,2e-7);proof=step>=4e-7;score_scale=min(den,1000000)
    def bound(obj,value):idx=np.flatnonzero(obj);return (idx,obj[idx],-inf,value)
    def point(x,orders=None):
        b=np.rint(x[n]).astype(int);cov=(recv+np.cumsum(b.sum(axis=1),axis=0))/d;alloc=b.sum(axis=(0,1));trips=[];times=[]
        for j in range(L):
            span=0
            for t in range(2):
                p,drive=tours[int(np.argmax(x[z[j,t]]))];p=orders[j,t] if orders is not None else p;load=int(b[j,t].sum())
                if load:
                    assert set(p)==set(np.flatnonzero(b[j,t])+1);mins=sigma+sigma_stop*len(p)+drive+unload*load;span=max(span,mins);trips.append(dict(round=h+j,truck=t+1,total=load,minutes=mins,stops=[dict(id=int(k),name=rows[k-1]['name'],qty=int(b[j,t,k-1])) for k in p]))
            times.append(span)
        deficit=np.maximum(0,a[active]-cov[:,active])*w[active]*g[active];Mr=np.max(deficit[:-1],axis=1) if L>1 else np.array([]);U=float((np.maximum(0,a[active]-cov[-1,active])*w[active]).sum());v3=float(Mr.sum()+L*U);base=float((L-1)*max(deficit[-1],default=0)+L*U);assert f1(alloc)<=cap+1e-7 and (not keep or sum(alloc)==total)
        from rev32_metrics import evaluate
        events=[];clock0=0;travel_total=0;key=[]
        for j in range(L):
            for t in range(2):
                p,drive=tours[int(np.argmax(x[z[j,t]]))];p=orders[j,t] if orders is not None else p
                key.extend(list(p)+[0]*(K-len(p)) if p else [K+1]+[0]*(K-1));travel_total+=drive
                clock=clock0+sigma;prev=0
                for k in p:
                    clock+=dist(prev,k)+sigma_stop+unload*b[j,t,k-1];events.append((clock,k-1,int(b[j,t,k-1])));prev=k
            clock0+=times[j]
        metrics=evaluate([dict(targetRate=a[k],stock=recv[k],demand=d[k],remaining=d[k]-recv[k],urgency=g[k]) for k in range(K)],b.sum(axis=1).tolist(),events,sum(times),travel_total,a[0],mn,h,key)
        return dict(f3Sigma=metrics['f3s'],totalTravelMinutes=metrics['travel'],shortfallIntegral=metrics['D'],rotationKey=metrics['rotationKey'],f1=f1(alloc),f2=sum(times),f3=v3,base=base,delay=v3-base,total=int(sum(alloc)),allocation=alloc.tolist(),finalAllocation=(recv+alloc).astype(int).tolist(),coverage=cov.tolist(),roundTimes=times,routes=trips,stopCount=sum(len(t['stops']) for t in trips),roundMaxShortfalls=Mr.tolist(),terminalShortfall=U)
    # Rev32 epsilon method: start at F3 minimum, tighten F2.
    from itertools import product
    from fractions import Fraction
    from math import lcm
    time_den=lcm(*[Fraction(str(float(v))).denominator for v in [sigma,sigma_stop,unload]+[v for _,v in tours]])
    time_scale=min(time_den,1000000);time_step=1/time_den;ttol=max(.4*time_step,1e-8);stol=max(.4*step,1e-8)
    # Exhaustive two-round search when the fixed volume fills four equal trucks.
    def full_two_rounds():
        if not (keep and not overflow and allocs and 2<=L<=3 and K<=6 and C[0]==C[1] and C[0]<=10 and total==4*C[0] and stock==total):return []
        c=int(C[0]);rad=c+1;powv=rad**np.arange(K,dtype=np.int64);bits=1<<np.arange(K);limit=time.monotonic()+min(15,max(0,(deadline-time.monotonic())*.25))
        q=np.indices((rad,)*(K-1),dtype=np.int16).reshape(K-1,-1).T;last=2*c-q.sum(axis=1);ok=(last>=0)&(last<=c);q=np.column_stack((q[ok],last[ok])).astype(np.int16);q=q[((q==0)|(q>=mn)).all(axis=1)]
        support=(q>0)@bits;codes=q@powv;size=rad**K;spans=np.full(size,np.inf);drives=np.full(size,np.inf);parts=np.full(size,-1,dtype=np.int16)
        ti={sum(1<<(k-1) for k in o):i for i,(o,v) in enumerate(tours)};tr=np.full(1<<K,np.inf);duration=tr.copy()
        for mask,i in ti.items():
            if mask:tr[mask]=tours[i][1];duration[mask]=tr[mask]+sigma+sigma_stop*len(tours[i][0])+unload*c
        for mask in range(1,1<<K):
            if mask not in ti:continue
            ii=np.flatnonzero(((support&mask)==mask)&(q[:,(bits&mask)>0].sum(axis=1)==c));other=support[ii]^mask;v=np.maximum(duration[mask],duration[other]);t=tr[mask]+tr[other];cc=codes[ii];good=(v<spans[cc]-1e-8)|((abs(v-spans[cc])<1e-8)&(t<drives[cc]-1e-8));cc=cc[good];spans[cc]=v[good];drives[cc]=t[good];parts[cc]=mask
        keepq=np.isfinite(spans[codes]);q=q[keepq];codes=codes[keepq];span1=spans[codes];drive1=drives[codes];def1=np.maximum(0,a[active]-(recv[active]+q[:,active])/d[active])*w[active]*g[active];mx1=def1.max(axis=1);sum1=def1.sum(axis=1);best={}
        for X in map(np.asarray,allocs):
            if time.monotonic()>limit:return []
            q2=X-q;ok=(q2>=0).all(axis=1)&(q2<=c).all(axis=1);ix=np.flatnonzero(ok);c2=q2[ix]@powv;ok=np.isfinite(spans[c2]);ix=ix[ok];c2=c2[ok]
            if not len(ix):continue
            term=np.maximum(0,a[active]-(recv[active]+X[active])/d[active])*w[active];F=span1[ix]+spans[c2];G=mx1[ix]+(L-2)*max(term*g[active])+L*sum(term);S=sum1[ix]+(L-2)*sum(term*g[active]);T=drive1[ix]+drives[c2]
            order=np.lexsort((np.round(T,8),np.round(S,8),np.round(G,8),np.round(F,8)));ff=np.round(F[order],8);chosen=order[np.r_[True,ff[1:]!=ff[:-1]]]
            for i in chosen:
                key=round(float(F[i]),8);rank=tuple(round(float(v[i]),8) for v in (G,S,T));prev=best.get(key)
                if prev is None or rank<prev[0]:best[key]=(rank,q[ix[i]].copy(),q2[ix[i]].copy())
        out=[];bestg=inf
        for F,(rank,q1,q2) in sorted(best.items()):
            if rank[0]>=bestg-1e-8:continue
            bestg=rank[0];xx=np.zeros(len(m.lb))
            for j,qq in enumerate([q1,q2]):
                mask=int(parts[int(qq@powv)]);sup=int((qq>0)@bits)
                for t,ma in enumerate([mask,sup^mask]):xx[n[j,t]]=np.where((bits&ma)>0,qq,0);xx[z[j,t,ti[ma]]]=1
            for j in range(2,L):xx[z[j,:,0]]=1
            p=point(xx);p['secondaryCertified']=False;p['representativeCertified']=False;out.append(p)
        return out
    two_points=full_two_rounds();points=[];extra=[];complete=False
    if two_points and L==2: min_time=None;complete=True
    elif two_points and L==3: m.lb[u[2]]=1;min_time=-1
    else:
        try:
            first=m.solve(f2*time_scale,deadline)
            min_time=first.fun/time_scale if first.status==0 else None
        except TimeoutError:min_time=None
        if min_time is None:raise TimeoutError('F2の最適値を確認できませんでした。')
    saved=[]
    while min_time is not None:
        try:
            sol=m.solve(f3*score_scale,deadline,extra)
            if sol.status==2:complete=bool(two_points) and proof and time_step>=4e-7;break
            if sol.status!=0:break
            f3opt=round((sol.fun/score_scale)/step)*step if proof else sol.fun/score_scale
            lex=m.solve(f2*time_scale,deadline,[bound(f3,f3opt+stol)])
            if lex.status!=0:break
            primary=point(lex.x);time_opt=primary['f2']
            if points and (primary['f2']>=points[-1]['f2']-1e-8 or primary['f3']<=points[-1]['f3']+1e-8):break
            primary['secondaryCertified']=False;primary['representativeCertified']=False
            points.append(primary);saved.append((lex.x,primary))
            if time_opt<=min_time+ttol:complete=proof and time_step>=4e-7;break
            extra=[bound(f2,time_opt-max(time_step/2,2e-7))]
            if len(points)>=100:break
        except TimeoutError:break
    # Same four primary/secondary objective values; enumerate quantity
    # patterns and equal-length shortest route orders to minimize D + rotation.
    def best_orders(x,limit):
        opts=[tour_options[frozenset(tours[int(np.argmax(x[z[j,t]]))][0])] for j in range(L) for t in range(2)]
        best=None
        for orders in product(*opts):
            if time.monotonic()>=limit:raise TimeoutError('代表計画の列挙時間上限')
            v=point(x,{(j,t):orders[j*2+t] for j in range(L) for t in range(2)})
            if best is None or (v['shortfallIntegral'],v['rotationKey'])<(best['shortfallIntegral'],best['rotationKey']):best=v
        return best
    for index,(x,primary) in enumerate(saved):
        try:
            lim=time.monotonic()+max(0,(deadline-time.monotonic())/max(1,len(saved)-index))
            secondary=[bound(f2,primary['f2']+ttol),bound(f3,primary['f3']+stol)]
            ss=m.solve(f3s*score_scale,lim,secondary)
            if ss.status!=0:continue
            secondary.append(bound(f3s,ss.fun/score_scale+stol))
            tr=m.solve(travel*time_scale,lim,secondary)
            if tr.status!=0:continue
            secondary.append(bound(travel,tr.fun/time_scale+ttol))
            best=best_orders(tr.x,lim);best['secondaryCertified']=True;best['representativeCertified']=False
            points[index]=best
            import copy
            mm=copy.deepcopy(m);bits=[]
            for q in n.ravel():
                values=np.arange(int(mm.ub[q])+1);v=mm.var((len(values),),hi=1,integer=True)
                mm.row(v,np.ones(len(v)),1,1);mm.row(np.r_[q,v],np.r_[1,-values],0,0);bits.append(v)
            exclusions=[];xx=tr.x
            for count in range(5000):
                matched=np.array([v[int(round(xx[q]))] for q,v in zip(n.ravel(),bits)])
                exclusions.append((matched,np.ones(len(matched)),-inf,len(matched)-1))
                sol=mm.solve(np.zeros(len(mm.lb)),lim,secondary+exclusions)
                if sol.status==2:best['representativeCertified']=True;break
                if sol.status!=0:break
                xx=sol.x;v=best_orders(xx,lim)
                if (v['shortfallIntegral'],v['rotationKey'])<(best['shortfallIntegral'],best['rotationKey']):
                    v['secondaryCertified']=True;v['representativeCertified']=False;best=v;points[index]=best
        except TimeoutError:continue
    pool=two_points+points;points=[];bestg=inf
    for p in sorted(pool,key=lambda p:(round(p['f2'],8),round(p['f3'],8),round(p['f3Sigma'],8),round(p['totalTravelMinutes'],8),round(p['shortfallIntegral'],8),p['rotationKey'])):
        if p['f3']<bestg-1e-8:points.append(p);bestg=p['f3']
    if L==2 and two_points:complete=True
    if not points:raise TimeoutError('P2の候補を時間内に確定できませんでした。条件を小さくするか、保存済み検証結果を参照してください。')
    for i,p in enumerate(points,1):p['id']=i
    return dict(shelters=rows,round=h,remainingRounds=L,keep=keep,p1=dict(f1=f1(lp.x[:K]),allocation=lp.x[:K].tolist(),theta=float(lp.x[-1])),p0=dict(f1=f0,allocation=p0.tolist(),etaUpper=f0-f1(lp.x[:K]),certified=True),prime=dict(total=total,allocation=prime.tolist(),certified=True),cap=cap,front=points,fullFront=complete,recommended=min((p for p in points if p['f2']<=points[0]['f2']+15+1e-8),key=lambda p:(p['f3'],p['f2']))['id'],method='Rev32 小規模探索（2回配送の列挙＋ε制約MILP、代表選定は証明時のみ認証）'+('・全非劣目的点を確認' if complete else '・時間内に確認した候補のみ（全非劣解は未証明）'))
