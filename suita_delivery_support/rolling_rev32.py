"""Scenario execution rules from Rev32 stage_data, settle_round and run_rolling_horizon.
Quantities are boxes; prior confirmations remain immutable in the UI.
"""
from math import ceil
from decimal import Decimal, ROUND_CEILING
from example_workflow import num
from allocation_fairness import allowed, quota_for_state, terminal_lp
DEMAND=[30,20,10,10,10,10]
XY=[(0,0),(2,1),(5,1),(1,4),(6,4),(2,7),(7,7)]
DEFAULT_TRAVEL=[[2*(abs(x-u)+abs(y-v)) for u,v in XY] for x,y in XY]

def vector(values,name,lo,hi,integer=False,n=6):
    if not isinstance(values,list) or len(values)!=n:raise ValueError(name+'：6か所分の値を入力してください')
    return [num(v,name,lo,hi,integer) for v in values]

def travel_matrix(value):
    if not isinstance(value,list) or len(value)!=7 or any(not isinstance(r,list) or len(r)!=7 for r in value):raise ValueError('移動時間は拠点を含む7×7行列で入力してください')
    mat=[[num(v,'移動時間',0,10000) for v in r] for r in value]
    if any(mat[i][i] for i in range(7)):raise ValueError('移動時間の対角線は0にしてください')
    return mat

def reason(stock,recv,demand,fleet,remaining,minimum=1,cap=10):
    active=[d-r>=minimum for d,r in zip(demand,recv)]; required=sum(a and r==0 for a,r in zip(active,recv))
    if not remaining:return 'horizon'
    if not any(active):return 'no_active'
    if stock<minimum:return 'stock_exhausted'
    if fleet*(cap//minimum)==0:return 'no_vehicle'
    if stock<minimum*required or remaining*fleet*(cap//minimum)<required:return 'required_visits_infeasible'
    return ''

def settle(data):
    stock=num(data.get('stock'),'在庫',0,10000,True);fleet=num(data.get('fleet'),'車両数',1,10,True)
    capacity=num(data.get('capacity',10),'積載容量',1,20,True)
    demand=vector(data.get('demand',DEMAND),'需要',1,10000,True);received=vector(data.get('received'),'累積配送量',0,10000,True)
    qty=vector(data.get('qty'),'実配送量',0,10000,True);mat=travel_matrix(data.get('travel',DEFAULT_TRAVEL))
    orders=data.get('orders')
    if not isinstance(orders,list) or len(orders)!=fleet:raise ValueError('車両ごとの訪問順を入力してください')
    if sum(qty)>stock or any(q>max(0,d-r) for q,d,r in zip(qty,demand,received)):raise ValueError('実配送量が在庫または受入余地を超えています')
    if 'targets' in data:
        targets=vector(data['targets'],'目標配分率',0,.999999999)
        if not allowed([r+q for r,q in zip(received,qty)],quota_for_state(targets,demand),received):
            raise ValueError('目標未達の避難所が残る回に、目標を超える追加配送はできません。')
    seen=[];durations=[];actual_orders=[]
    for order in orders:
        if not isinstance(order,list):raise ValueError('訪問順を確認してください')
        ids=[num(v,'避難所番号',1,6,True) for v in order]
        if len(set(ids))!=len(ids) or any(qty[i-1]==0 for i in ids) or sum(qty[i-1] for i in ids)>capacity:raise ValueError('実績の訪問先・車両容量に不整合があります')
        seen+=ids;actual_orders.append(ids)
        durations.append(5+sum(mat[i][j] for i,j in zip([0]+ids,ids+[0]))+5*len(ids)+.5*sum(qty[i-1] for i in ids) if ids else 0)
    if sorted(seen)!=[i+1 for i,q in enumerate(qty) if q]:raise ValueError('正の実配送先は全車両でちょうど1回指定してください')
    measured=data.get('minutes') not in (None,'')
    minutes=num(data['minutes'],'実所要時間',0,100000) if measured else max(durations,default=0)
    return dict(qty=qty,targetsAtConfirmation=data.get('targets'),orders=actual_orders,minutes=minutes,timeMeasured=measured,demand=demand,travel=mat,stockBefore=stock,fleet=fleet,capacity=capacity)

def ex_post(history,demand,targets,gamma,stock,fleet,horizon=3,initial_stock=None,capacity=10):
    # Rev32 uses the final observation's demand/targets/gamma for ALL horizon slots;
    # if stopped early, repeat cumulative actuals and use zero time thereafter.
    recv=list(initial_stock) if initial_stock is not None else [0]*6;value=0.;mins=0.;w=[1/(1-a) for a in targets]
    for h in range(horizon):
        old=recv[:]
        if h<len(history):
            recv=[a+b for a,b in zip(recv,history[h]['qty'])];mins+=history[h]['minutes']
        e=[max(0,a-r/d) if d-o>=1 else 0 for a,r,d,o in zip(targets,recv,demand,old)]
        value+=max((wi*gi*ei for wi,gi,ei in zip(w,gamma,e)),default=0) if h<horizon-1 else horizon*sum(wi*ei for wi,ei in zip(w,e))
    quotas=[ceil(a*d-1e-10) for a,d in zip(targets,demand)]
    shortages=[max(0,q-r) for q,r in zip(quotas,recv)]
    surplus=[max(0,r-q) for q,r in zip(quotas,recv)]
    gap=[max(0,a-r/d) for a,r,d in zip(targets,recv,demand)]
    return dict(targetBoxes=quotas,targetShortageBoxes=shortages,targetSurplusBoxes=surplus,
        totalTargetShortage=sum(shortages),totalTargetSurplus=sum(surplus),
        shortageAndSurplus=bool(sum(shortages) and sum(surplus)),
        maxShortfallPoints=100*max(gap,default=0),maxNormalizedShortfall=max((x*wi for x,wi in zip(gap,w)),default=0),
        F2ex=mins,F3ex=value,executedRounds=len(history),stopReason=reason(stock,recv,demand,fleet,horizon-len(history),cap=capacity),endStock=stock,cumulative=recv,belowAspiration=[i+1 for i,(r,d,a) in enumerate(zip(recv,demand,targets)) if r/d<a-1e-12],unvisited=[i+1 for i,r in enumerate(recv) if r==0])

def aspiration(targets,theta,delta,step=.1):
    if not -1+1e-9<theta<-1e-9:return None
    exact=[a-theta*(1-a) for a in targets];new=[]
    for a in exact:
        rounded=float((Decimal(str(round(a/step,9))).to_integral_value(rounding=ROUND_CEILING))*Decimal(str(step))) if step else a
        new.append(a if rounded>=1 else rounded)
    t=min((b-a)/(1-a) for a,b in zip(targets,new))
    return dict(targets=new,exactTargets=exact,delta=delta/(1-t),theta=theta)

def upper_theta(state):
    # P1 objective and auxiliary theta LP, as upper_allocation.m.
    import numpy as np
    from scipy.optimize import linprog
    d=np.array([r['demand'] for r in state['shelters']],float);recv=np.array([r['received'] for r in state['shelters']],float)
    a=np.array(state.get('targets',[state['target']]*len(d)));w=1/(1-a);slope=w/d;c=w*(a-recv/d);mn=state['minVisit'];R=state['rounds'];caps=state.get('vehicleCapacities',[state['hubs'][0]['vehicles'][0]['capacity']]*2)
    active=d-recv>=mn;lo=mn*(active&(recv==0));hi=np.where(active,np.minimum(d-recv,R*max(caps)),0)
    A=np.vstack([np.column_stack((-np.diag(slope)[active],-np.ones(active.sum()))),np.r_[np.ones(len(d)),0]])
    b=np.r_[-c[active],min(state['hubs'][0]['stock'],R*sum(caps))];f=np.r_[-.0001*slope,1];bounds=list(zip(lo,hi))+[(None,None)]
    gaps=np.maximum(0,np.array(quota_for_state(a,d))-recv)
    t=terminal_lp(f,A,b,lo,hi,gaps,float(b[-1]),np.r_[np.zeros(len(d)),1])
    return float(t.x[-1])
