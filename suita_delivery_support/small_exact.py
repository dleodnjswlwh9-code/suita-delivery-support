"""Small grid example: independent rev32 MILP, not the city route heuristic.
All quantities are boxes. F1/F3 definitions are from rev32_f1/evaluate_plan.
F2 keeps continuous minute units, matching rev32_trip_times. Strictly better F3
is enumerated by epsilon constraints; completeness is asserted only after proof.
"""
from itertools import combinations, permutations
from math import inf
from delivery_selection import choose_plan
from allocation_fairness import policy, REV32, TARGET_FIRST, quota_for_state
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
        return milp(obj,integrality=self.int,bounds=Bounds(self.lb,self.ub),constraints=LinearConstraint(A,lb,ub),options={'mip_rel_gap':0.0})
    def vector(self,ids,w):
        a=np.zeros(len(self.lb));a[np.asarray(ids).ravel()]=np.asarray(w).ravel();return a

def solve_exact(s, *, interactive=False):
    deadline=inf  # no arbitrary elapsed-time cutoff (Rev32 certified MILP)
    rows=s['shelters'];K=len(rows);L=s['rounds'];h=s['round'];C=s.get('vehicleCapacities',[s['hubs'][0]['vehicles'][0]['capacity']]*2);V=len(C);stock=s['hubs'][0]['stock'];mn=s['minVisit'];a=np.asarray(s.get('targets',[s['target']]*K),dtype=float);sigma_stop=float(s.get('sigmaStop',5));rho=float(s.get('rho',.0001));keep=s.get('keep',True)
    d=np.array([r['demand'] for r in rows],float);recv=np.array([r['received'] for r in rows],float);g=np.array([r['gamma'] for r in rows]);w=1/(1-a);slope=w/d;g0=w*(a-recv/d);active=d-recv>=mn;required=active&(recv==0);lo=mn*required.astype(int);hi=np.where(active,np.minimum(d-recv,L*max(C)),0).astype(int)
    if not active.any() or stock<mn or max(C)<mn:raise ValueError('追加配送可能な避難所・在庫・車両がありません。')
    allocation_policy=policy(s.get('allocationPolicy',REV32))
    fair=allocation_policy==TARGET_FIRST
    quota=np.array(quota_for_state(a,d,recv,mn),dtype=int)
    limit=np.maximum(quota,recv).astype(int)
    gaps=np.maximum(0,quota-recv).astype(int)
    # If reaching all target quotas is impossible even in the aggregate
    # relaxation, no round can allow new above-target deliveries.
    restricted=fair and (sum(gaps)>min(stock,L*sum(C)) or (gaps>hi).any())
    if restricted:hi=np.minimum(hi,np.maximum(0,limit-recv)).astype(int)
    def fair_ok(cumulative):
        if not fair:return np.ones(np.asarray(cumulative).shape[:-1],dtype=bool)
        v=np.asarray(cumulative)
        return (v<=limit).all(axis=-1)|(v>=quota).all(axis=-1)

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
        m=Model();n=m.var((L,V,K),hi=np.broadcast_to(np.minimum(high,max(C)),(L,V,K)),integer=True);y=m.var((L,V,K),hi=1,integer=True);u=m.var((L,),hi=1,integer=True);m.lb[u[0]]=1
        for k in range(K):m.row(n[:,:,k],np.ones((L,V)),low[k],high[k])
        m.row(n,np.ones_like(n),hi=stock)
        for j in range(L):
            for t in range(V):
                m.row(n[j,t],np.ones(K),hi=C[t])
                for k in range(K):
                    m.row([n[j,t,k],y[j,t,k]],[1,-min(high[k],C[t])],hi=0);m.row([n[j,t,k],y[j,t,k]],[-1,mn],hi=0);m.row([y[j,t,k],u[j]],[1,-1],hi=0)
            m.row(np.r_[y[j].ravel(),u[j]],np.r_[np.ones(V*K),-1],lo=0)
            for k in range(K):m.row(y[j,:,k],np.ones(V),hi=1)
            for t in range(V-1):
                if C[t]==C[t+1]:m.row(np.r_[n[j,t],n[j,t+1]],np.r_[np.ones(K),-np.ones(K)],lo=0) # equal-capacity symmetry
            if j:m.row([u[j],u[j-1]],[1,-1],hi=0)
        # met[j]=1 only if every target is reached by the end of round j.
        # Otherwise the cumulative quantity cannot create new excess over the
        # integer target/minimum-lot threshold; earlier receipts remain fixed.
        if fair and not restricted and (gaps>0).any():
            met=m.var((L,),hi=1,integer=True)
            for j in range(L):
                for k in range(K):
                    ids=n[:j+1,:,k].ravel()
                    m.row(np.r_[ids,met[j]],np.r_[np.ones(len(ids)),-gaps[k]],lo=0)
                    m.row(np.r_[ids,met[j]],np.r_[np.ones(len(ids)),-max(0,int(high[k]-max(0,limit[k]-recv[k])))],hi=max(0,limit[k]-recv[k]))
        return m,n,y,u
    def add_f1_cap(m,n,cap):
        for k in np.flatnonzero(active):
            coef=-rho*slope.copy();coef[k]-=slope[k]
            m.row(n,np.tile(coef,(L,V,1))*100000,hi=(cap-g0[k]-rho*sum(g0))*100000)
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
        for k in np.flatnonzero(active):m.row(np.r_[n[:,:,k].ravel(),th],np.r_[np.full(V*L,-slope[k]),-1],hi=-g0[k])
        obj=m.vector(n,np.tile(-rho*slope,(L,V,1)));obj[th]=1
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
    if keep:m.row(n,np.ones_like(n),total,total)
    allocs=[];overflow=False
    def collect(prefix,left):
        nonlocal overflow
        k=len(prefix)
        if overflow:return
        if k==K:
            if left==0 and f1(np.asarray(prefix))<=cap+tol and fair_ok(recv+np.asarray(prefix)):
                allocs.append(prefix)
                if len(allocs)>20000:overflow=True
            return
        for q in range(max(int(lo[k]),left-int(sum(hi[k+1:]))),min(int(hi[k]),left-int(sum(lo[k+1:])))+1):collect(prefix+[q],left-q)
    for volume in ([total] if keep else range(max(mn,int(sum(lo))),total+1)):
        collect([],volume)
        if overflow:break
    if not overflow and allocs:
        lam=m.var((len(allocs),),hi=1,integer=True)
        m.row(lam,np.ones(len(allocs)),1,1)
        for k in range(K):m.row(np.r_[n[:,:,k].ravel(),lam],np.r_[np.ones(V*L),-np.asarray(allocs)[:,k]],0,0)
    xy=[(0,0)]+[(r['x'],r['y']) for r in rows]
    table=s.get('travel')
    dist=(lambda i,j:table[i][j]) if table else (lambda i,j:2*(abs(xy[i][0]-xy[j][0])+abs(xy[i][1]-xy[j][1])))
    sigma=s.get('sigma0',5);unload=s.get('beta',.1)*s.get('boxUnits',5)
    tours=[((),0)]
    for size in range(1,min(K,max(C)//mn)+1):
        for subset in combinations([k+1 for k in range(K) if hi[k]>0],size):
            best=min(permutations(subset),key=lambda p:sum(dist(i,j) for i,j in zip((0,)+p,p+(0,))))
            tours.append((best,sum(dist(i,j) for i,j in zip((0,)+best,best+(0,)))))
    z=m.var((L,V,len(tours)),hi=1,integer=True);H=m.var((L,),hi=inf,integer=False);e=m.var((L,K),hi=np.tile(np.where(active,a,0),(L,1)));M=m.var((max(0,L-1),),hi=inf)
    for j in range(L):
        for t in range(V):
            m.row(z[j,t],np.ones(len(tours)),1,1)
            for k in range(K):
                hit=[i for i,(p,_) in enumerate(tours) if k+1 in p];m.row(np.r_[z[j,t,hit],y[j,t,k]],np.r_[np.ones(len(hit)),-1],0,0)
            m.row(np.r_[z[j,t],n[j,t],H[j]],np.r_[[v+sigma+sigma_stop*len(p) if p else 0. for p,v in tours],np.full(K,unload),-1.],hi=0)
        for k in np.flatnonzero(active):
            m.row(np.r_[n[:j+1,:,k].ravel(),e[j,k]],np.r_[np.full(V*(j+1),-1/d[k]),-1],hi=recv[k]/d[k]-a[k])
            if j<L-1:m.row([e[j,k],M[j]],[w[k]*g[k],-1],hi=0)
    for j in range(L):
        for t in range(V-1):
            if C[t]==C[t+1]:m.row([z[j,t,0],z[j,t+1,0]],[1,-1],hi=0)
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
        weight=Fraction(str(float(g[k])))/(1-Fraction(str(float(a[k]))));denominators.extend([(weight/Fraction(int(d[k]))).denominator,(weight*Fraction(str(float(a[k])))).denominator, ((1/(1-Fraction(str(float(a[k])))))/Fraction(int(d[k]))).denominator,(Fraction(str(float(a[k])))/(1-Fraction(str(float(a[k]))))).denominator])
    den=lcm(*denominators) if denominators else 1
    step=1/den;strict=max(step/2,2e-7);proof=step>=4e-7;score_scale=min(den,1000000)
    def bound(obj,value):idx=np.flatnonzero(obj);return (idx,obj[idx],-inf,value)
    def point(x,orders=None):
        b=np.rint(x[n]).astype(int);cov=(recv+np.cumsum(b.sum(axis=1),axis=0))/d;alloc=b.sum(axis=(0,1));trips=[];times=[]
        for j in range(L):
            span=0
            for t in range(V):
                p,drive=tours[int(np.argmax(x[z[j,t]]))];p=orders[j,t] if orders is not None else p;load=int(b[j,t].sum())
                if load:
                    assert set(p)==set(np.flatnonzero(b[j,t])+1);mins=sigma+sigma_stop*len(p)+drive+unload*load;span=max(span,mins);trips.append(dict(round=h+j,truck=t+1,total=load,minutes=mins,stops=[dict(id=int(k),name=rows[k-1]['name'],qty=int(b[j,t,k-1])) for k in p]))
            times.append(span)
        deficit=np.maximum(0,a[active]-cov[:,active])*w[active]*g[active];Mr=np.max(deficit[:-1],axis=1) if L>1 else np.array([]);U=float((np.maximum(0,a[active]-cov[-1,active])*w[active]).sum());v3=float(Mr.sum()+L*U);assert fair_ok(np.rint(cov*d)).all();base=float((L-1)*max(deficit[-1],default=0)+L*U);assert f1(alloc)<=cap+1e-7 and (not keep or sum(alloc)==total)
        from rev32_metrics import evaluate
        events=[];clock0=0;travel_total=0;key=[]
        for j in range(L):
            for t in range(V):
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
    # Exact finite enumeration for one, two or three used rounds. For a fixed round
    # quantity vector, the shortest possible makespan and then shortest driving
    # distance are separable by round. Retain ALL tied quantity vectors and
    # partitions before D and the rotating lexicographic representative rule.
    def rolling_equal_trucks(two_only=False):
        used=2 if two_only else L
        if not (used in (1,2,3) and 1<=V<=10 and all(v==C[0] for v in C) and C[0]<=20 and K<=6 and not overflow and allocs):return None
        # Use the integer score/time lattice as in Rev32 model_grid.m.
        # Avoid exceeding the reliable integer mantissa range; the original
        # MILP remains an exact-search fallback for structurally large cases.
        max_t=L*(sigma+(K+1)*max(dist(i,j) for i in range(K+1) for j in range(K+1))+K*sigma_stop+unload*max(C))
        if den*time_den*max(1,max_t)*max(1,float(sum(w*g)))>2**48:return None
        if used==3 and len(allocs)>1000:return None
        c=int(C[0]); bits=1<<np.arange(K)
        if two_only and not (L==3 and V==2 and total<=2*V*c):return None
        maxima=np.minimum(hi,c).astype(int)
        # Mixed-radix quantity codes avoid allocating the full capacity^K grid.
        rad=maxima+1;size=int(np.prod(rad,dtype=np.int64));powers=np.cumprod(np.r_[1,rad[:-1]],dtype=np.int64)
        if size>2000000:return None
        q=np.indices(tuple(maxima+1),dtype=np.int16).reshape(K,-1).T
        min_total=min(map(sum,allocs))
        sums=q.sum(axis=1); ok=(sums<=min(total,V*c))&(sums>=max(0,min_total-(used-1)*V*c))&((q==0)|(q>=mn)).all(axis=1)
        if used==1:ok &= sums>=min_total
        q=q[ok]; sums=sums[ok]; codes=q@powers; support=(q>0)@bits
        spans=np.full(size,np.inf); drives=np.full(size,np.inf)
        ti={sum(1<<(k-1) for k in o):i for i,(o,v) in enumerate(tours)}
        tr=np.full(1<<K,np.inf); work=tr.copy(); tr[0]=work[0]=0
        for mask,i in ti.items():
            if mask:tr[mask]=tours[i][1];work[mask]=tr[mask]+sigma+sigma_stop*len(tours[i][0])
        def partitions_of(mask):
            if not mask:
                yield ();return
            first=mask&-mask;sub=mask
            while sub:
                if sub&first and sub in ti:
                    for rest in partitions_of(mask^sub):
                        if len(rest)<V:yield (sub,)+rest
                sub=(sub-1)&mask
        partitions={sup:list(partitions_of(sup)) for sup in range(1<<K)}
        for sup in range(1,1<<K):
            ii=np.flatnonzero(support==sup)
            if not len(ii):continue
            allparts=[(part,sum(tr[ma] for ma in part)) for part in partitions[sup]]
            for start in range(0,len(ii),8192):
                jj=ii[start:start+8192];cc=codes[jj];vals=q[jj];best_span=np.full(len(jj),np.inf);best_drive=np.full(len(jj),np.inf)
                times={}
                for ma in ti:
                    if ma and (ma&sup)==ma:
                        load=vals[:,(bits&ma)>0].sum(axis=1);times[ma]=np.where(load<=c,work[ma]+unload*load,np.inf)
                for part,t in allparts:
                    v=np.maximum.reduce([times[ma] for ma in part])
                    good=np.isfinite(v)&((v<best_span-1e-8)|((v==best_span)&(t<best_drive-1e-8)))
                    best_span[good]=v[good];best_drive[good]=t
                spans[cc]=best_span;drives[cc]=best_drive
        good=np.isfinite(spans[codes])&(sums>0);q=q[good];codes=codes[good];sums=sums[good];support=support[good]
        def score(values):return np.rint(values*den).astype(np.int64)
        def ticks(values):return np.rint(values*time_den).astype(np.int64)
        def1=score(np.maximum(0,a[active]-(recv[active]+q[:,active])/d[active])*w[active]*g[active])
        mx1=def1.max(axis=1); sum1=def1.sum(axis=1); best={}
        spans[0]=drives[0]=0.
        first_ok=fair_ok(recv+q)
        def retain(F,rank,quantities):
            old=best.get(F)
            if old is None or rank<old[0]:best[F]=(rank,[quantities])
            elif rank==old[0]:old[1].append(quantities)
        for X in map(np.asarray,allocs):
            term=np.maximum(0,a[active]-(recv[active]+X[active])/d[active])*w[active]
            U=int(score(term).sum());weighted=score(term*g[active]);Mterm=int(weighted.max());Sterm=int(weighted.sum())
            if used==1:
                if (X>c).any() or not fair_ok(recv+X):continue
                code=int(X@powers)
                if not np.isfinite(spans[code]):continue
                retain(int(ticks(spans[code])),(U,0,int(ticks(drives[code]))),[X.copy()]);continue
            q2=X-q; ix=np.flatnonzero((q2>=0).all(axis=1)&(q2<=c).all(axis=1)&first_ok)
            c2=q2[ix]@powers; valid=np.isfinite(spans[c2]);ix=ix[valid];c2=c2[valid]
            if not len(ix):continue
            F=ticks(spans[codes[ix]]+spans[c2]); G=mx1[ix]+(L-2)*Mterm+L*U; S=sum1[ix]+(L-2)*Sterm; T=ticks(drives[codes[ix]]+drives[c2])
            order=np.lexsort((T,S,G,F));ff=F[order]
            firsts=np.flatnonzero(np.r_[True,ff[1:]!=ff[:-1]])
            for j0,j1 in zip(firsts,np.r_[firsts[1:],len(order)]):
                i=order[j0];key=int(F[i]);rank=tuple(int(v[i]) for v in (G,S,T));old=best.get(key)
                if old is not None and rank>old[0]:continue
                for j in order[j0:j1]:
                    if (int(G[j]),int(S[j]),int(T[j]))!=rank:break
                    retain(key,rank,[q[ix[j]].copy(),q2[ix[j]].copy()])
        from functools import lru_cache
        if used==3:
            # Exact dominance pruning: the best attainable F2 for two further
            # nonempty rounds is bounded below by relaxing quantities to support
            # and total load. An already feasible 1/2-round point may dominate
            # this bound, but equality is retained for the representative tie.
            round_cap=min(V*c,total)
            min_h=np.full((1<<K,round_cap+1),np.inf)
            np.minimum.at(min_h,(support,sums),spans[codes])
            two_lb=np.full((1<<K,2*round_cap+1),np.inf)
            tot_idx=np.add.outer(np.arange(round_cap+1),np.arange(round_cap+1)).ravel()
            for ma in range(1,1<<K):
                if not np.isfinite(min_h[ma]).any():continue
                for mb in range(ma,1<<K):
                    if not np.isfinite(min_h[mb]).any():continue
                    val=(min_h[ma,:,None]+min_h[mb,None,:]).ravel()
                    np.minimum.at(two_lb[ma|mb],tot_idx,val)
            # Refresh feasible incumbents while enumerating three-round plans.
            # This is important when stock cannot fit in two rounds; there are
            # no one/two-round incumbents in that case. Only strict dominance
            # is pruned, and equality remains available for representative ties.
            def incumbent_grid():
                times=np.asarray(sorted(best.keys()))
                return times,np.minimum.accumulate([best[t][0][0] for t in times])
            bt,bg=incumbent_grid()
            def possible(F,G):
                if not len(bt):return np.ones(np.asarray(F).shape,dtype=bool)
                # All feasible times and relaxed support durations are on
                # the same lattice; infinity is a provably infeasible bound.
                finite=np.isfinite(F)
                tick=np.where(finite,np.rint(np.where(finite,F,0)*time_den),np.iinfo(np.int64).max)
                ii=np.searchsorted(bt,tick,side='right')-1
                jj=np.searchsorted(bt,tick,side='left')-1
                # Equal shortage at a strictly slower lower-bound time is
                # also dominated. Keep exact objective ties for representatives.
                return finite&((ii<0)|(G<=bg[np.maximum(ii,0)]))&((jj<0)|(G<bg[np.maximum(jj,0)]))
            @lru_cache(maxsize=16)
            def split_grid(shape):
                return np.indices(shape,dtype=np.int16).reshape(K,-1).T
            for X in map(np.asarray,allocs):
                term=np.maximum(0,a[active]-(recv[active]+X[active])/d[active])*w[active]
                tU=L*int(score(term).sum());tM=int(score(term*g[active]).max())
                rem=X-q; rs=rem.sum(axis=1)
                ix=np.flatnonzero((rem>=0).all(axis=1)&(rem<=2*c).all(axis=1)&(rs>=2)&(rs<=2*round_cap)&first_ok)
                yy=rem[ix];lbs=spans[codes[ix]]+two_lb[(yy>0)@bits,rs[ix]]
                lower=mx1[ix]+tM+tU
                valid=np.isfinite(lbs)&possible(lbs,lower)
                ix=ix[valid];lbs=lbs[valid];lower=lower[valid]
                order_lb=np.lexsort((lower,lbs))
                for count,k in enumerate(order_lb):
                    if count%8==0:bt,bg=incumbent_grid()
                    if not possible(lbs[k],lower[k]):continue
                    i=ix[k]
                    Y=rem[i];yl=np.maximum(0,Y-c);yh=np.minimum(c,Y);shape=tuple(yh-yl+1)
                    qq=split_grid(shape)+yl
                    ss=qq.sum(axis=1)
                    ok=(ss>0)&(ss<=round_cap)&(rs[i]-ss>0)&(rs[i]-ss<=round_cap)&((qq==0)|(qq>=mn)).all(axis=1)&(((Y-qq)==0)|((Y-qq)>=mn)).all(axis=1)
                    ok &= fair_ok(recv+q[i]+qq)
                    qq=qq[ok]; b2=qq@powers;b3=int(Y@powers)-b2
                    times=spans[codes[i]]+spans[b2]+spans[b3]
                    take=np.isfinite(times)&possible(times,mx1[i]+tM+tU)
                    if not take.any():continue
                    qq=qq[take];b2=b2[take];b3=b3[take];F=ticks(times[take])
                    df=score(np.maximum(0,a[active]-(recv[active]+q[i,active]+qq[:,active])/d[active])*w[active]*g[active])
                    G=mx1[i]+df.max(axis=1)+tU
                    S=sum1[i]+df.sum(axis=1)
                    T=ticks(drives[codes[i]]+drives[b2]+drives[b3])
                    take=possible(F/time_den,G)
                    if not take.any():continue
                    qq=qq[take];F=F[take];G=G[take];S=S[take];T=T[take]
                    order=np.lexsort((T,S,G,F));ff=F[order];firsts=np.flatnonzero(np.r_[True,ff[1:]!=ff[:-1]])
                    for j0,j1 in zip(firsts,np.r_[firsts[1:],len(order)]):
                        k=order[j0];key=int(F[k]);rank=tuple(int(v[k]) for v in (G,S,T));old=best.get(key)
                        if old is not None and rank>old[0]:continue
                        for j in order[j0:j1]:
                            if (int(G[j]),int(S[j]),int(T[j]))!=rank:break
                            retain(key,rank,[q[i].copy(),qq[j].copy(),(Y-qq[j]).copy()])
        @lru_cache(maxsize=8192)
        def best_round(qtuple,beforetuple):
            qq=np.asarray(qtuple);before=np.asarray(beforetuple,dtype=float);sup=int((qq>0)@bits);code=int(qq@powers)
            if not sup:return (),(),0.
            winner=None
            for part in partitions[sup]:
                loads=[int(qq[(bits&ma)>0].sum()) for ma in part]
                if max(loads)>c or abs(max(work[ma]+unload*load for ma,load in zip(part,loads))-spans[code])>1e-7 or abs(sum(tr[ma] for ma in part)-drives[code])>1e-7:continue
                for orders in product(*(tour_options[frozenset(tours[ti[ma]][0])] for ma in part)):
                    # Trucks are interchangeable: descending loads, then lex route.
                    pairs=sorted(zip(part,loads,orders),key=lambda x:(-x[1],x[2]))
                    events=[];key=[]
                    for ma,load,o in pairs:
                        key.extend(list(o)+[0]*(K-len(o)));clock=sigma;prev=0
                        for k in o:
                            clock+=dist(prev,k)+sigma_stop+unload*qq[k-1];events.append((clock,k-1,qq[k-1]));prev=k
                    key.extend(([K+1]+[0]*(K-1))*(V-len(pairs)))
                    cur=before.copy();last=0;D=0
                    def gap():return int(score(np.maximum(0,a[active]-cur[active]/d[active])*w[active]*g[active]).sum())
                    for now,k,amount in sorted(events):
                        now_tick=int(ticks(now));D+=(now_tick-last)*gap();cur[k]+=amount;last=now_tick
                    D+=(int(ticks(spans[code]))-last)*gap()
                    rank=(D,tuple(key))
                    if winner is None or rank<winner[0]:winner=(rank,tuple(p[0] for p in pairs),tuple(p[2] for p in pairs),D)
            if winner is None:raise ValueError('代表経路の再検算に失敗しました。')
            return winner[1:]
        out=[];bestg=inf
        for F,(rank,allq) in sorted(best.items()):
            if rank[0]>=bestg:continue
            bestg=rank[0];winner=None
            for quantities in allq:
                xx=np.zeros(len(m.lb));before=recv.copy();orders={};Dkey=0
                for j in range(L):
                    qq=quantities[j] if j<len(quantities) else np.zeros(K,dtype=int)
                    part,order,Dpart=best_round(tuple(map(int,qq)),tuple(map(int,before)));Dkey+=int(Dpart)
                    for t in range(V):
                        ma=part[t] if t<len(part) else 0;xx[n[j,t]]=np.where((bits&ma)>0,qq,0);xx[z[j,t,ti[ma]]]=1;orders[j,t]=order[t] if t<len(order) else ()
                    before+=qq
                p=point(xx,orders);tie=(Dkey,p['rotationKey'])
                if winner is None or tie<winner[0]:winner=(tie,p)
            p=winner[1];p['secondaryCertified']=True;p['representativeCertified']=True;out.append(p)
        return out or None
    rolling_points=rolling_equal_trucks()
    two_points=rolling_points if rolling_points is not None else ((rolling_equal_trucks(two_only=True) or []) if interactive else []);points=[];extra=[];complete=False
    if rolling_points is not None or (two_points and L==2): min_time=None;complete=True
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
        except TimeoutError:break
    # Same four primary/secondary objective values; enumerate quantity
    # patterns and equal-length shortest route orders to minimize D + rotation.
    def best_orders(x,limit):
        opts=[tour_options[frozenset(tours[int(np.argmax(x[z[j,t]]))][0])] for j in range(L) for t in range(V)]
        best=None
        for orders in product(*opts):
            if time.monotonic()>=limit:raise TimeoutError('代表計画の列挙時間上限')
            v=point(x,{(j,t):orders[j*V+t] for j in range(L) for t in range(V)})
            if best is None or (v['shortfallIntegral'],v['rotationKey'])<(best['shortfallIntegral'],best['rotationKey']):best=v
        return best
    for index,(x,primary) in enumerate(saved if not interactive else []):
        try:
            lim=inf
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
            while True:
                matched=np.array([v[int(round(xx[q]))] for q,v in zip(n.ravel(),bits)])
                exclusions.append((matched,np.ones(len(matched)),-inf,len(matched)-1))
                sol=mm.solve(np.zeros(len(mm.lb)),lim,secondary+exclusions)
                if sol.status==2:best['representativeCertified']=True;break
                if sol.status!=0:break
                xx=sol.x;v=best_orders(xx,lim)
                if (v['shortfallIntegral'],v['rotationKey'])<(best['shortfallIntegral'],best['rotationKey']):
                    v['secondaryCertified']=True;v['representativeCertified']=False;best=v;points[index]=best
        except TimeoutError:continue
    if rolling_points is not None:
        points=rolling_points
    else:
        pool=two_points+points;points=[];bestg=inf
        for p in sorted(pool,key=lambda p:(round(p['f2'],8),round(p['f3'],8),round(p['f3Sigma'],8),round(p['totalTravelMinutes'],8),round(p['shortfallIntegral'],8),p['rotationKey'])):
            if p['f3']<bestg-1e-8:points.append(p);bestg=p['f3']
    if L==2 and two_points:complete=True
    if not points:raise TimeoutError('P2の候補を確定できませんでした。条件を小さくするか、保存済み検証結果を参照してください。')
    for i,p in enumerate(points,1):
        p['id']=i
        if interactive and L==3 and rolling_points is None:
            # A three-round plan could tie the two-round primary point; only
            # strict unrestricted enumeration proves the global representative.
            p['secondaryCertified']=False;p['representativeCertified']=False
    return dict(allocationPolicy=allocation_policy,targetQuota=quota.tolist(),targetRestricted=bool(restricted),shelters=rows,round=h,remainingRounds=L,keep=keep,p1=dict(f1=f1(lp.x[:K]),allocation=lp.x[:K].tolist(),theta=float(lp.x[-1])),p0=dict(f1=f0,allocation=p0.tolist(),etaUpper=f0-f1(lp.x[:K]),certified=True),prime=dict(total=total,allocation=prime.tolist(),certified=True),cap=cap,front=points,fullFront=complete,scoreGrid=den if rolling_points is not None else None,timeGrid=time_den if rolling_points is not None else None,recommended=choose_plan(points)['id'],method=('小規模探索（有限列挙）' if rolling_points is not None else '配送候補の比較（代表計画の証明状況を個別表示）' if interactive else '小規模探索（列挙＋ε制約MILP）')+('・全非劣目的点を確認' if complete else '・確認済みの候補のみ（全非劣解は未証明）'))
