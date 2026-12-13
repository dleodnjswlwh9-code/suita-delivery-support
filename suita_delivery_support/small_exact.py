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
    if keep:m.row(n,np.ones_like(n),lo=total)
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
    f2=m.vector(H,np.ones(L))
    f3=np.zeros(len(m.lb));f3[M]=1;f3[e[-1]]=L*w

    # F3 lattice: all inputs are rational decimal values; a safe strict step for standard examples.
    from fractions import Fraction
    from math import lcm
    denominators=[]
    for k in np.flatnonzero(active):
        weight=Fraction(str(float(g[k])))/(1-Fraction(str(float(a[k]))));denominators.extend([(weight/Fraction(int(d[k]))).denominator,(weight*Fraction(str(float(a[k])))).denominator, (Fraction(str(float(w[k])))/Fraction(int(d[k]))).denominator])
    den=lcm(*denominators) if denominators else 1
    step=1/den;strict=max(step/2,2e-7);proof=step>=4e-7
    def bound(obj,value):idx=np.flatnonzero(obj);return (idx,obj[idx],-inf,value)
    def point(x):
        b=np.rint(x[n]).astype(int);cov=(recv+np.cumsum(b.sum(axis=1),axis=0))/d;alloc=b.sum(axis=(0,1));trips=[];times=[]
        for j in range(L):
            span=0
            for t in range(2):
                p,drive=tours[int(np.argmax(x[z[j,t]]))];load=int(b[j,t].sum())
                if load:
                    assert set(p)==set(np.flatnonzero(b[j,t])+1);mins=sigma+sigma_stop*len(p)+drive+unload*load;span=max(span,mins);trips.append(dict(round=h+j,truck=t+1,total=load,minutes=mins,stops=[dict(id=int(k),name=rows[k-1]['name'],qty=int(b[j,t,k-1])) for k in p]))
            times.append(span)
        deficit=np.maximum(0,a[active]-cov[:,active])*w[active]*g[active];Mr=np.max(deficit[:-1],axis=1) if L>1 else np.array([]);U=float((np.maximum(0,a[active]-cov[-1,active])*w[active]).sum());v3=float(Mr.sum()+L*U);base=float((L-1)*max(deficit[-1],default=0)+L*U);assert f1(alloc)<=cap+1e-7 and (not keep or sum(alloc)==total)
        return dict(f1=f1(alloc),f2=sum(times),f3=v3,base=base,delay=v3-base,total=int(sum(alloc)),allocation=alloc.tolist(),finalAllocation=(recv+alloc).astype(int).tolist(),coverage=cov.tolist(),roundTimes=times,routes=trips,stopCount=sum(len(t['stops']) for t in trips),roundMaxShortfalls=Mr.tolist(),terminalShortfall=U)
    points=[];extra=[];complete=False
    while True:
        try:
            sol=m.solve(f2,deadline,extra)
            if sol.status==2:complete=proof;break
            if sol.status!=0:break
            time_opt=float(sol.fun);ex=extra+[bound(f2,time_opt+1e-7)]
            lex=m.solve(f3,deadline,ex) if L>1 else sol
            if lex.status!=0:break
            p=point(lex.x)
            if points and (p['f3']>=points[-1]['f3']-1e-8 or p['f2']<=points[-1]['f2']+1e-8):break
            points.append(p)
            if p['f3']<1e-9:complete=proof or len(points)==1;break
            extra=[bound(f3,p['f3']-strict)]
            if len(points)>=100:break
        except TimeoutError:break
    if not points:raise TimeoutError('P2の候補を時間内に確定できませんでした。条件を小さくするか、保存済み検証結果を参照してください。')
    for i,p in enumerate(points,1):p['id']=i
    return dict(shelters=rows,round=h,remainingRounds=L,keep=keep,p1=dict(f1=f1(lp.x[:K]),allocation=lp.x[:K].tolist()),p0=dict(f1=f0,allocation=p0.tolist(),etaUpper=f0-f1(lp.x[:K]),certified=True),prime=dict(total=total,allocation=prime.tolist(),certified=True),cap=cap,front=points,fullFront=complete,recommended=min((p for p in points if p['f2']<=points[0]['f2']+15+1e-8),key=lambda p:(p['f3'],p['f2']))['id'],method='小規模MILP（今回の入力で再計算）'+('・全非劣目的点を確認' if complete else '・時間内に確認した候補のみ（全非劣解は未証明）'))
