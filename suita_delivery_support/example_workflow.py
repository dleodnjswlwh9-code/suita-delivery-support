"""Transport example input/output adapter for the SAME Suita planning engine.

No optimization or saved result data in this module. The example's box is
one integer quantity unit; the real Suita quantity unit remains 人日分.
"""
from __future__ import annotations
import copy
import math
import kit_planning
import p2_kit_optimizer
import rolling_actual
from allocation_fairness import policy, TARGET_FIRST

# Input presets only, from rev32_example.m and the manual §12.
PRESETS={
    'six':dict(xy=[(2,1),(5,1),(1,4),(6,4),(2,7),(7,7)],d=[30,20,10,10,10,10],g=[1.0,1.7,1.0,1.0,1.0,1.2],stock=40,cap=10),
    'four':dict(xy=[(1,2),(4,1),(2,5),(5,4)],d=[20,10,10,10],g=[1,1.5,1,1],stock=18,cap=6),
}


def defaults(mode='six'):
    m=PRESETS[mode]
    return dict(mode=mode,unit='箱',allocationPolicy=TARGET_FIRST,target=.5,delta=0.,rounds=3,round=1,minVisit=1,sigmaStop=5,
        hubs=[dict(name='拠点',stock=m['stock'],vehicles=[dict(capacity=m['cap'],count=2)])],
        shelters=[dict(id=i+1,name=f'避難所{i+1}',x=x,y=y,demand=m['d'][i],received=0,visited=False,gamma=m['g'][i]) for i,(x,y) in enumerate(m['xy'])],history=[])


def num(x,name,lo,hi,integer=False):
    try:
        if isinstance(x,bool):raise ValueError()
        v=float(x)
    except (ValueError,TypeError,OverflowError):raise ValueError(name+'：数値を入力してください。')
    if not math.isfinite(v) or not lo<=v<=hi or (integer and v!=int(v)):
        raise ValueError(f'{name}：{lo}～{hi}の'+('整数' if integer else '数値')+'を入力してください。')
    return int(v) if integer else v


def config(data,previous=None):
    mode=data.get('mode','six')
    if not isinstance(mode,str) or mode not in PRESETS:raise ValueError('例題を選択してください。')
    s=copy.deepcopy(previous) if previous is not None else defaults(mode)
    if s['mode']!=mode:raise ValueError('例題を変更する場合は初期化してください。')
    if s['rounds']<1:raise ValueError('配送回数の上限に達しました。')
    s['target']=num(data.get('target',s['target']),'目標配分率',0,.999999999999)
    s['delta']=num(data.get('delta',s['delta']),'配分評価許容幅',0,2)
    if data.get('keep',True) is not True:raise ValueError('総量下限は常に適用します。')
    s['keep']=True
    s['allocationPolicy']=policy(data.get('allocationPolicy',s.get('allocationPolicy',TARGET_FIRST)))
    if previous is not None and s['allocationPolicy']!=previous.get('allocationPolicy',TARGET_FIRST):raise ValueError('配分方針の変更は初期化後に行ってください。')
    s['compute']=data.get('compute','auto')
    if s['compute'] not in ('auto','fresh'):raise ValueError('計算方式が不正です。')
    if previous is None:
        s['hubs'][0]['stock']=num(data.get('stock',s['hubs'][0]['stock']),'在庫',0,1000,True)
        s['rounds']=num(data.get('rounds',3),'配送可能回数',1,3,True)
        s['hubs'][0]['vehicles'][0]['capacity']=num(data.get('capacity',s['hubs'][0]['vehicles'][0]['capacity']),'車両容量',1,20,True)
        s['minVisit']=num(data.get('minVisit',1),'最小配送量',1,20,True)
        s['boxUnits']=num(data.get('boxUnits',5),'1箱の物資単位b',1,100,True)
        s['sigma0']=num(data.get('sigma0',5),'積込時間',0,120)
        s['sigmaStop']=num(data.get('sigmaStop',s.get('sigmaStop',5)),'立ち寄り作業時間',0,120)
        s['beta']=num(data.get('beta',.1),'物資単位当たり荷卸し時間',0,10)
        cap2=num(data.get('capacity2',s['hubs'][0]['vehicles'][0]['capacity']),'車両2容量',1,20,True)
        s['vehicleCapacities']=[s['hubs'][0]['vehicles'][0]['capacity'],cap2]
        if 'travel' in data:
            travel=data['travel']
            if not isinstance(travel,list) or len(travel)!=len(s['shelters'])+1 or any(not isinstance(row,list) or len(row)!=len(travel) for row in travel):raise ValueError('移動時間表は拠点を含む正方行列にしてください。')
            s['travel']=[[num(cell,'移動時間',0,200) for cell in row] for row in travel]
            if any(s['travel'][i][i]!=0 for i in range(len(travel))):raise ValueError('移動時間表の対角線は0にしてください。')
        if 'xy' in data:
            xy=data['xy']
            if not isinstance(xy,list) or len(xy)!=len(s['shelters']):raise ValueError('避難所の座標を確認してください。')
            for row,coord in zip(s['shelters'],xy):
                if not isinstance(coord,list) or len(coord)!=2:raise ValueError('避難所の座標を確認してください。')
                row['x']=num(coord[0],'X座標',0,100);row['y']=num(coord[1],'Y座標',0,100)
        if 'received' in data:
            if not isinstance(data['received'],list) or len(data['received'])!=len(s['shelters']):raise ValueError('供給済量の項目数を確認してください。')
            for row,v in zip(s['shelters'],data['received']):
                row['received']=num(v,'供給済量',0,row['demand'],True)
                row['visited']=row['received']>0
        if 'rho' in data and abs(num(data['rho'],'ρ',0.000001,.01)-.0001)>1e-12:raise ValueError('ρはモデル固定値0.0001です。')
        if 'boxUnits' not in data:s['boxUnits']=5
    d=data.get('demand',[r['demand'] for r in s['shelters']]);g=data.get('gamma',[r['gamma'] for r in s['shelters']])
    if not isinstance(d,list) or not isinstance(g,list) or len(d)!=len(s['shelters']) or len(g)!=len(d):raise ValueError('避難所の入力数を確認してください。')
    for r,v,w in zip(s['shelters'],d,g):
        r['demand']=num(v,'需要',1,1000,True);r['gamma']=num(w,'緊急度',1,100)
        if r['received']>r['demand']:raise ValueError('需要は供給済量以上を入力してください。')
    if s['minVisit']>max(s.get('vehicleCapacities',[s['hubs'][0]['vehicles'][0]['capacity']]*2)):
        raise ValueError('最小配送量は車両容量以下にしてください。')
    if s['hubs'][0]['stock']<s['minVisit']:
        raise ValueError('在庫が最小配送量に達していません。')
    return s


def shared_input(s):
    """Adapt input ONLY. Hub index 1 is an inactive slot in the existing
    two-hub interface; there is physically one virtual depot and two trucks.
    Synthetic lat/lng fields satisfy the shared input schema; the route
    matrix always comes from the input grid, never the city coordinates.
    """
    stock=s['hubs'][0]['stock'];cap=s['hubs'][0]['vehicles'][0]['capacity']
    payload=dict(targetRate=s['target'],rho=.0001,totalKits=stock,truckCount=2,
        maxRounds=s['rounds'],minKits=s['minVisit'],stopWorkMinutes=s.get('sigmaStop',5),
        vehicles=[dict(capacityKg=2000,count=2)],
        hubStockKits=[stock,0],vehicleHubCounts=[{'2t':2,'4t':0},{'2t':0,'4t':0}],loadingParallel=[2,1],
        p2DeltaF1=s['delta'],currentRound=s['round'],p0MipGapPercent=.1,
        shelters=[dict(name=r['name'],lat=34.78+r['y']*.001,lng=135.53+r['x']*.001,
            demandKits=r['demand'],stockKits=r['received'],visited=r['visited'],urgency=r['gamma'],targetRate=s.get('targets',[s['target']]*len(s['shelters']))[i]) for i,r in enumerate(s['shelters'])])
    clean=kit_planning.clean_input(payload,example_capacity=cap)
    # Two identical coordinate rows only for the inactive second slot.
    xy=[(0,0),(0,0)]+[(r['x'],r['y']) for r in s['shelters']]
    matrix=p2_kit_optimizer.TravelMatrix([[2*(abs(x-a)+abs(y-b)) for a,b in xy] for x,y in xy],loading=5,prep=s.get('sigmaStop',5),unloading=.5)
    return payload,clean,matrix


def solve_shared(s,*,return_raw=False):
    """Use exactly the city's P1 LP, P0/P0′ MILP and P2 route search."""
    payload,clean,matrix=shared_input(s)
    ideal=kit_planning.solve_p1(clean)
    raw=p2_kit_optimizer.optimize_p2_kit(payload,driving_matrix=matrix,
        matrix_source='example-grid',matrix_note='仮想格子：縦横1区画2分',clean=clean)
    p0=raw['p0'];prime=raw['p0Prime'];front=[]
    for q in raw['p2Alternatives']:
        routes=[];cov=[];cumulative=[r['received'] for r in s['shelters']]
        for route in q['routes']:
            stops=[dict(id=t['index']+1,name=t['name'],qty=t['kits']) for t in route['stops']]
            routes.append(dict(round=route['round']+s['round']-1,truck=route['truck'],total=route['kits'],minutes=route['timeMin'],stops=stops))
        for i in range(s['rounds']):
            for rt in routes:
                if rt['round']==s['round']+i:
                    for stop in rt['stops']:cumulative[stop['id']-1]+=stop['qty']
            cov.append([v/r['demand'] for v,r in zip(cumulative,s['shelters'])])
        front.append(dict(id=q['candidateId'],f1=q['f1Route'],f2=q['f2Minutes'],f3=q['f3'],total=q['deliveredKits'],
            allocation=[r['deliveredKits'] for r in q['shelters']],routes=routes,coverage=cov,roundTimes=q['roundTimesMinutes']))
    result=dict(allocationPolicy=TARGET_FIRST,excessConstraintVerified=True,targetQuota=raw['targetQuota'],shelters=copy.deepcopy(s['shelters']),round=s['round'],remainingRounds=s['rounds'],keep=True,
        p1=dict(f1=ideal['f1'],allocation=ideal['allocations']),
        p0=dict(f1=p0['f1Feasible'],allocation=p0['plannedAdditions'],etaUpper=p0['etaUpperBound'],certified=bool(p0['certified'])),
        prime=dict(total=prime['totalKits'],allocation=prime['plannedAdditions'],certified=prime['maxCertifiedReduced']),
        cap=p0['f1Feasible']+s['delta'],front=front,recommended=raw['recommendedId'],
        method='吹田市と共通の配分・配送計算（探索候補内の比較）')
    return (result,raw) if return_raw else result


def solve(s,*,return_raw=False):
    """The small example uses the rev32 formulation; city mode stays heuristic."""
    from reference_results import lookup,audit
    from small_exact import solve_exact
    result=lookup(s) if s.get('compute','auto')=='auto' else None
    if result is None:
        result=solve_exact(s)
        audit(s,result)
    # Adapt audited plans to the existing actual-delivery validator.
    candidates=[]
    for p in result['front']:
        candidates.append(dict(candidateId=p['id'],verifiedRouteConstraints=True,p0BoundSatisfied=True,allocationPolicy=TARGET_FIRST,excessConstraintVerified=True,
          shelters=[dict(name=r['name'],stockKits=r['received'],demandKits=r['demand'],targetRate=s.get('targets',[s['target']]*len(s['shelters']))[i],targetQuotaKits=result['targetQuota'][i]) for i,r in enumerate(s['shelters'])],
          routes=[dict(round=rt['round']-s['round']+1,hub=0,truck=rt['truck'],kits=rt['total'],timeMin=rt['minutes'],stops=[dict(index=t['id']-1,kits=t['qty']) for t in rt['stops']]) for rt in p['routes']],
          hubStockKits=[s['hubs'][0]['stock'],0],availableKits=s['hubs'][0]['stock'],maxRounds=s['rounds']))
    raw=dict(p2Alternatives=candidates)
    return (result,raw) if return_raw else result


def advance(state,result,body,raw):
    """Use shared actual-delivery validation, then adapt the next input."""
    s=copy.deepcopy(state);now=s['round'];pid=num(body['id'],'計画ID',1,1000,True)
    plan=next((q for q in result['front'] if q['id']==pid),None)
    candidate=next((q for q in raw['p2Alternatives'] if q['candidateId']==pid),None)
    if plan is None or candidate is None:raise ValueError('配送計画を選択してください。')
    allowed={str(t['id']):t['qty'] for route in plan['routes'] if route['round']==now for t in route['stops']}
    actual=body.get('actual',{})
    if not isinstance(actual,dict) or set(actual)!=set(allowed):raise ValueError('今回の配送実績を確認してください。')
    q={k:num(v,'実配送量',0,allowed[k],True) for k,v in actual.items()}
    supp=num(body.get('replenishment',0),'追加補給量',0,1000,True)
    minutes=num(body.get('minutes',plan['roundTimes'][0]),'実所要時間',0,10000)
    try:
        confirmed=rolling_actual.confirm_round(candidate,1,[q.get(str(r['id']),0) for r in s['shelters']],minutes)
    except rolling_actual.ActualDeliveryError as e:
        raise ValueError(str(e).replace('人日分','箱').replace('北南部','拠点')) from e
    for r,u in zip(s['shelters'],confirmed['shelters']):
        r['received']=u['stockAfterKits'];r['visited']=r['visited'] or u['visited']
    s['hubs'][0]['stock']=confirmed['remainingTotalKits']+supp
    # Preserve the selected round's immutable plan so that operators can reopen
    # every previous round even after a new optimization has replaced its front.
    priority = body.get('priority', 'urgency')
    if priority not in ('time', 'urgency', 'balance', 'fairness'):
        raise ValueError('配送計画の優先基準を確認してください。')
    round_routes = [copy.deepcopy(rt) for rt in plan['routes'] if rt['round'] == now]
    before_shelters = [dict(id=r['id'], name=r['name'], x=r['x'], y=r['y'],
                            demand=r['demand'], received=r['received'], gamma=r['gamma'])
                       for r in state['shelters']]
    s['history'].append(dict(
        round=now, id=pid, priority=priority, manualSelection=bool(body.get('manualSelection',False)),
        delta=state['delta'], reason=str(body.get('reason',''))[:500],
        planned=sum(allowed.values()), actual=confirmed['actualKits'],
        replenishment=supp, stock=s['hubs'][0]['stock'],
        minutes=confirmed['usedMinutes'],
        routes=round_routes, sheltersBefore=before_shelters,
        deliveredByShelter=[q.get(str(r['id']), 0) for r in state['shelters']],
    ))
    s['round']+=1;s['rounds']=confirmed['remainingRounds']
    return s


def replenish(state,body):
    """Add replenished stock only after confirmed actuals, before recalculation.

    An exhausted delivery horizon can be explicitly renewed (1-3 rounds).
    This does NOT erase received quantities, visits or delivery history.
    """
    s=copy.deepcopy(state)
    if not s['history']:raise ValueError('配送実績が登録されていません。')
    added=num(body.get('replenishment',0),'追加補給量',0,1000,True)
    unfilled=any(r['received']<r['demand'] for r in s['shelters'])
    if not unfilled:raise ValueError('全避難所の必要量が満たされています。')
    if s['rounds']==0:
        new_rounds=num(body.get('extraRounds',0),'追加配送回数',1,3,True)
        s['rounds']=new_rounds
    elif 'extraRounds' in body and body['extraRounds'] not in (0,None):
        raise ValueError('追加配送回数は既定の回数が終了した場合のみ設定できます。')
    if s['hubs'][0]['stock']+added<s['minVisit']:
        raise ValueError('在庫が不足しています。追加補給量を確認してください。')
    s['hubs'][0]['stock']+=added
    s['history'][-1]['replenishment']+=added
    s['history'][-1]['stockAfterReplenishment']=s['hubs'][0]['stock']
    return s
