"""Validate a REPORTED actual delivery round before carrying it into the next P1.

The previous P1/P0/P2 is a plan, never automatically an actual delivery.
No internet, no implied proof of real-world delivery. The researcher must
explicitly confirm each amount after the vehicles return.
"""
from math import isfinite
from allocation_fairness import allowed, quota_for_state, TARGET_FIRST

class ActualDeliveryError(ValueError):
    pass


def _checked_target_plan(p2):
    if p2.get('allocationPolicy')!=TARGET_FIRST or p2.get('excessConstraintVerified') is not True:
        raise ActualDeliveryError('旧計算結果です。目標達成優先モデルで再計算してください。')
    try:
        rows=p2['shelters'];initial=[s['stockKits'] for s in rows]
        targets=[s['targetRate'] for s in rows];demand=[s['demandKits'] for s in rows]
        if not all(type(v) is int and v>=0 for v in initial+demand):raise ValueError()
        if not all(isinstance(t,(int,float)) and 0<=t<1 for t in targets):raise ValueError()
        quotas=quota_for_state(targets,demand)
        if any(s.get('targetQuotaKits')!=q for s,q in zip(rows,quotas)):raise ValueError()
        R=p2['maxRounds'];cum=initial.copy()
        if type(R) is not int or not 1<=R<=50:raise ValueError()
        waves=[[0]*len(rows) for _ in range(R)]
        for route in p2['routes']:
            r=route['round']
            if type(r) is not int or not 1<=r<=R:raise ValueError()
            for st in route['stops']:
                i,q=st['index'],st['kits']
                if type(i) is not int or not 0<=i<len(rows) or type(q) is not int or q<0:raise ValueError()
                waves[r-1][i]+=q
        for wave in waves:
            cum=[a+b for a,b in zip(cum,wave)]
            if not allowed(cum,quotas,initial):raise ValueError()
        return initial,quotas
    except (TypeError,ValueError,KeyError,IndexError,OverflowError):
        raise ActualDeliveryError('配送計画の目標達成優先条件を確認できません。再計算してください。') from None

def confirm_round(p2, round_number, quantities, actual_minutes=None):
    if not isinstance(p2, dict) or not p2.get('verifiedRouteConstraints') or not p2.get('p0BoundSatisfied'):
        raise ActualDeliveryError('検証済みのP2配送計画が必要です。')
    initial,quotas=_checked_target_plan(p2)
    if isinstance(round_number,bool) or not isinstance(round_number,int) or round_number!=1:
        raise ActualDeliveryError('現在の計画では第1回の実績のみ次期に引き継げます。')
    shelters=p2.get('shelters'); routes=p2.get('routes')
    if not isinstance(shelters,list) or not isinstance(routes,list) or not shelters:
        raise ActualDeliveryError('配送計画の施設別データがありません。')
    if not isinstance(quantities,list) or len(quantities)!=len(shelters):
        raise ActualDeliveryError('実配送量は対象施設すべてについて入力してください。')
    permitted=[0]*len(shelters); source=[None]*len(shelters)
    for route in routes:
        if route.get('round') != round_number:continue
        hub=route.get('hub')
        if hub not in (0,1):raise ActualDeliveryError('車両の出発拠点が不正です。')
        for stop in route.get('stops',[]):
            idx=stop.get('index');q=stop.get('kits')
            if not isinstance(idx,int) or isinstance(idx,bool) or idx<0 or idx>=len(shelters) or not isinstance(q,int) or q<0:
                raise ActualDeliveryError('配送量・施設番号が不正です。')
            if source[idx] is not None and source[idx]!=hub:
                raise ActualDeliveryError('同一施設の出庫拠点が複数あります。')
            source[idx]=hub;permitted[idx]+=q
    actual=[]; per_hub=[0,0]; update=[]
    for i,(s,value) in enumerate(zip(shelters,quantities)):
        if isinstance(value,bool) or not isinstance(value,int) or value<0 or value>permitted[i]:
            raise ActualDeliveryError(f'{s.get("name","避難所")}：実配送量は0～{permitted[i]}人日分です。')
        stock=s.get('stockKits');demand=s.get('demandKits')
        if not isinstance(stock,int) or stock<0 or not isinstance(demand,int) or demand<=0:
            raise ActualDeliveryError('施設別の初期備蓄・必要量が不正です。')
        if stock+value>max(stock,demand):
            raise ActualDeliveryError('実配送量が必要量を超えています：'+str(s.get('name')))
        if value:
            if source[i] is None:raise ActualDeliveryError('計画外の配送先が含まれています。')
            per_hub[source[i]]+=value
        actual.append(value)
        update.append(dict(name=s['name'],plannedKits=permitted[i],actualKits=value,
            stockBeforeKits=stock,stockAfterKits=stock+value,
            demandKits=demand,coverageAfter=(stock+value)/demand,
            visited=value>0))
    hub_stocks=p2.get('hubStockKits'); available=p2.get('availableKits')
    if not isinstance(hub_stocks,list) or len(hub_stocks)!=2 or any(not isinstance(x,int) or x<0 for x in hub_stocks):
        raise ActualDeliveryError('北南部の在庫情報がありません。')
    if not isinstance(available,int) or available<0:
        raise ActualDeliveryError('総物資量が不正です。')
    remaining=[hub_stocks[h]-per_hub[h] for h in (0,1)]
    if any(v<0 for v in remaining):raise ActualDeliveryError('拠点在庫を超えて出庫しています。')
    if available!=sum(hub_stocks):
        raise ActualDeliveryError('総在庫量と拠点別在庫が一致しません。')
    total=sum(actual)
    max_rounds=p2.get('maxRounds')
    if isinstance(max_rounds,bool) or not isinstance(max_rounds,int) or max_rounds<1:
        raise ActualDeliveryError('残りの配送回数が不正です。')
    finalized=max_rounds==1
    # Paper (79)-(80): the time budget of the next period is the old budget minus
    # the time ACTUALLY used (H_nu^ex). Default to the planned round time only
    # when no actual time is reported.
    planned_minutes=max((float(rt.get('timeMin',0)) for rt in routes if rt.get('round')==round_number),default=0.)
    if actual_minutes is None or actual_minutes=='':
        used_minutes=planned_minutes;minutes_source='planned'
    else:
        if isinstance(actual_minutes,bool):raise ActualDeliveryError('実際の所要時間（分）が不正です。')
        try:used_minutes=float(actual_minutes)
        except (TypeError,ValueError):raise ActualDeliveryError('実際の所要時間（分）が不正です。')
        if not isfinite(used_minutes) or used_minutes<0 or used_minutes>100000:
            raise ActualDeliveryError('実際の所要時間（分）は0～100000で入力してください。')
        minutes_source='actual'
    total_limit=p2.get('maxTotalMinutes')
    remaining_minutes=(max(0.,float(total_limit)-used_minutes)
                       if isinstance(total_limit,(int,float)) and not isinstance(total_limit,bool) else None)
    return dict(round=round_number,finalized=finalized,canContinue=not finalized,
        allocationPolicy=TARGET_FIRST,excessConstraintObserved=allowed([a+b for a,b in zip(initial,actual)],quotas,initial),
        actualKits=total,actualByHub=per_hub,
        remainingHubStockKits=remaining,remainingTotalKits=available-total,
        remainingRounds=max_rounds-round_number,
        usedMinutes=used_minutes,usedMinutesSource=minutes_source,
        remainingTotalMinutes=remaining_minutes,
        shelters=update)


def simulate_through_round(p2, round_number):
    """Simulate every planned wave through a chosen cutoff (1..R).

    This is *scenario* accounting, not evidence that a delivery occurred.
    It intentionally does not change the one-round actual-reporting contract.
    """
    if not isinstance(p2, dict) or not p2.get('verifiedRouteConstraints') or not p2.get('p0BoundSatisfied'):
        raise ActualDeliveryError('検証済みのP2配送計画が必要です。')
    _checked_target_plan(p2)
    R = p2.get('maxRounds')
    if (isinstance(R, bool) or not isinstance(R, int) or not 1 <= R <= 50 or
            isinstance(round_number, bool) or not isinstance(round_number, int)
            or not 1 <= round_number <= R):
        raise ActualDeliveryError('再計画する配送回は1～配送回数上限の範囲で選択してください。')
    shelters, routes = p2.get('shelters'), p2.get('routes')
    hub_stock = p2.get('hubStockKits')
    available = p2.get('availableKits')
    if (not isinstance(shelters, list) or not shelters or len(shelters) > 200
            or not isinstance(routes, list) or not isinstance(hub_stock, list)
            or len(hub_stock) != 2 or any(type(x) is not int or x < 0 for x in hub_stock)
            or type(available) is not int or available != sum(hub_stock)):
        raise ActualDeliveryError('配送計画の施設・拠点在庫を確認してください。')
    quantities = [0] * len(shelters)
    per_hub = [0, 0]
    wave_minutes = [0.] * R
    summary = [dict(round=i+1, kits=0, vehicles=0, timeMin=0.) for i in range(R)]
    for rt in routes:
        if not isinstance(rt, dict):
            raise ActualDeliveryError('配送経路の形式を確認してください。')
        r, hub, kits, t = (rt.get('round'), rt.get('hub'), rt.get('kits'), rt.get('timeMin'))
        if (type(r) is not int or not 1 <= r <= R or type(hub) is not int or hub not in (0,1)
                or type(kits) is not int or kits < 0 or not isinstance(t, (int,float))
                or isinstance(t,bool) or not isfinite(float(t)) or float(t) < 0):
            raise ActualDeliveryError('配送経路の回・拠点・配送量・時間に不正があります。')
        if not isinstance(rt.get('stops'),list):
            raise ActualDeliveryError('配送経路に施設別配送量がありません。')
        route_sum = 0
        for stop in rt['stops']:
            if not isinstance(stop,dict):raise ActualDeliveryError('配送先情報を確認してください。')
            idx, q = stop.get('index'), stop.get('kits')
            if type(idx) is not int or not 0 <= idx < len(shelters) or type(q) is not int or q < 0:
                raise ActualDeliveryError('配送量・施設番号が不正です。')
            route_sum += q
            if r <= round_number: quantities[idx] += q
        if route_sum != kits:
            raise ActualDeliveryError('配送経路と配送箱数が一致しません。')
        wave_minutes[r-1] = max(wave_minutes[r-1], float(t))
        summary[r-1]['kits'] += kits
        summary[r-1]['vehicles'] += 1
        summary[r-1]['timeMin'] = wave_minutes[r-1]
        if r <= round_number:per_hub[hub] += kits
    updates = []
    for i, (row,q) in enumerate(zip(shelters,quantities)):
        if not isinstance(row,dict):raise ActualDeliveryError('避難所の情報を確認してください。')
        stock,demand = row.get('stockKits'),row.get('demandKits')
        if type(stock) is not int or type(demand) is not int or stock < 0 or demand < 0 or stock+q > max(stock,demand):
            raise ActualDeliveryError('避難所の必要量を超える配送があります。')
        updates.append(dict(name=row['name'],plannedKits=q,actualKits=q,
            stockBeforeKits=stock,stockAfterKits=stock+q,
            demandKits=demand,coverageAfter=(stock+q)/max(1,demand),visited=q>0))
    remaining = [hub_stock[h]-per_hub[h] for h in (0,1)]
    if any(x < 0 for x in remaining):raise ActualDeliveryError('拠点在庫量を超える配送があります。')
    consumed_minutes = sum(wave_minutes[:round_number])
    total_limit = p2.get('maxTotalMinutes')
    if isinstance(total_limit, (int,float)) and not isinstance(total_limit,bool):
        if not isfinite(float(total_limit)) or consumed_minutes > float(total_limit)+1e-6:
            raise ActualDeliveryError('累積作業時間上限を超えています。')
        left_minutes = max(0.,float(total_limit)-consumed_minutes)
    else:left_minutes=None
    max_round_minutes=p2.get('maxRoundMinutes')
    if isinstance(max_round_minutes, (int,float)) and not isinstance(max_round_minutes,bool):
        if any(m > float(max_round_minutes)+1e-6 for m in wave_minutes[:round_number]):
            raise ActualDeliveryError('配送回の時間上限を超えています。')
    delivered = sum(quantities)
    if delivered != sum(per_hub) or delivered > available:
        raise ActualDeliveryError('拠点別出庫量と避難所の配送量が一致しません。')
    if delivered <= 0:raise ActualDeliveryError('選択した時点まで配送量がありません。')
    return dict(round=round_number, finalized=(round_number==R),
        canContinue=(round_number<R), scenarioOnly=True,allocationPolicy=TARGET_FIRST,excessConstraintObserved=True,
        actualKits=delivered,actualByHub=per_hub,
        remainingHubStockKits=remaining,remainingTotalKits=available-delivered,
        remainingRounds=R-round_number,
        usedMinutes=consumed_minutes,usedMinutesSource='planned',
        remainingTotalMinutes=left_minutes,
        shelters=updates,roundSummaries=summary,
        fullyAllocated=(delivered==available),
        stockNotScheduled=max(0,available-sum(rt['kits'] for rt in routes)))
