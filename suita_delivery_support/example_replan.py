"""Re-optimize remaining example deliveries after a selected completed planning round.

All quantities are integer boxes. Prior deliveries are assumed completed for the
scenario; this is not a dispatch confirmation or actual-arrival record.
"""
from example_workflow import defaults, num
from small_exact import solve_exact
from allocation_fairness import policy, TARGET_FIRST
from rolling_rev32 import vector, travel_matrix, DEFAULT_TRAVEL, reason, settle, ex_post

from delivery_selection import choose_plan, PRIORITIES, DEFAULT_PRIORITY

def example_initial_defaults():
    """MATLAB Rev32 §9 inputs, shared by the template, browser and API.

    The selectable urgency/delta start at the previous valid setting
    (shelter-specific urgency, 0.02). No replenishment in the base scenario.
    Original Rev32 inputs and objectives, plus the round-end target-first constraint.
    """
    s=defaults('six')
    hub=s['hubs'][0]
    return dict(demand=[r['demand'] for r in s['shelters']],
                initialStock=[r['received'] for r in s['shelters']],
                targets=[int(s['target']*100)]*len(s['shelters']),
                gamma=[r['gamma'] for r in s['shelters']],
                xy=[[r['x'],r['y']] for r in s['shelters']],
                depotStock=hub['stock'],initialFleet=hub['vehicles'][0]['count'],
                capacity=hub['vehicles'][0]['capacity'],maxRounds=s['rounds'],
                sigma=s['sigmaStop'],delta=.02,keep=True,replenishment=0,
                allocationPolicy=TARGET_FIRST)

DEMAND=tuple(example_initial_defaults()['demand'])
# The general MILP supports longer horizons; the example UI bounds the problem size.
MAX_EXAMPLE_ROUNDS=6


def build_initial_state(data):
    """Use original Rev32 example inputs unless explicit operator settings are provided."""
    base=example_initial_defaults()
    s=defaults('six')
    s['allocationPolicy']=policy(data.get('allocationPolicy',TARGET_FIRST))
    targets=vector(data.get('targets',base['targets']),'目標配分率',0,95)
    gamma=vector(data.get('gamma',base['gamma']),'緊急度',1,10)
    demand=vector(data.get('demand',list(DEMAND)),'必要量',1,10000,True)
    initial=vector(data.get('initialStock',[0]*6),'初期備蓄量',0,10000,True)
    stock=num(data.get('depotStock',base['depotStock']),'拠点在庫',0,1000,True)
    fleet=num(data.get('initialFleet',base['initialFleet']),'車両数',1,10,True)
    cap=num(data.get('capacity',base['capacity']),'積載容量',1,20,True)
    rounds=num(data.get('maxRounds',base['maxRounds']),'最大配送回数',1,MAX_EXAMPLE_ROUNDS,True)
    if data.get('keep',True) is not True:raise ValueError('総量下限は常に適用します。')
    keep=True
    stopped=reason(stock,initial,demand,fleet,rounds,cap=cap)
    if stopped:
        raise ValueError({'no_active':'全避難所の必要量を充足しているため、追加配送は不要です','stock_exhausted':'拠点在庫が不足しています','no_vehicle':'配送可能な車両がありません','required_visits_infeasible':'必須訪問先すべてに最小配送量を届ける条件を満たしていません'}[stopped])
    s.update(rounds=rounds,target=targets[0]/100,targets=[t/100 for t in targets],delta=num(data.get('delta',base['delta']),'配分の調整幅',0,.5),
             sigmaStop=num(data.get('sigma',5),'立ち寄り作業時間',5,5,True),keep=keep,
             vehicleCapacities=[cap]*fleet,strictRepresentative=True,adoptAspiration=data.get('adoptAspiration',False) is True)
    s['hubs'][0]['stock']=stock
    s['hubs'][0]['vehicles'][0].update(capacity=cap,count=fleet)
    for row,g,d,b in zip(s['shelters'],gamma,demand,initial):
        row.update(gamma=g,demand=d,received=b,visited=bool(b))
    return s


def build_replan_state(data):
    base=example_initial_defaults()
    gamma = data.get('gamma')
    targets = data.get('targets')
    received = data.get('received')
    if not all(isinstance(x, list) and len(x) == 6 for x in (gamma, targets, received)):
        raise ValueError('避難所6か所の目標・緊急度・配送済量を確認してください')
    gamma = [num(v, '緊急度', 1, 10) for v in gamma]
    targets = [num(v, '目標配分率', 0, 99.999999999) / 100 for v in targets]
    recv = vector(received,'配送済量',0,10000,True)
    demand=vector(data.get('demand',list(DEMAND)),'需要',1,10000,True)
    travel=travel_matrix(data.get('travel',DEFAULT_TRAVEL))
    initial = vector(data.get('initialStock',[0]*6),'初期備蓄量',0,10000,True)
    previous_total = sum(recv)-sum(initial)
    max_rounds=num(data.get('maxRounds',base['maxRounds']),'最大配送回数',1,MAX_EXAMPLE_ROUNDS,True)
    if max_rounds==1:raise ValueError('最大配送回数に達しています')
    round_done = num(data.get('throughRound'), '再配分時点', 1, max_rounds-1, True)
    refill = num(data.get('replenishment', 0), '追加補給量', 0, 1000, True)
    extra = num(data.get('additionalVehicles', 0), '車両増減数', -10, 10, True)
    depot_stock=num(data.get('depotStock',base['depotStock']),'初期拠点在庫',0,1000,True)
    initial_fleet=num(data.get('initialFleet',base['initialFleet']),'初期車両数',1,10,True)
    cap=num(data.get('capacity',base['capacity']),'積載容量',1,20,True)
    if data.get('keep',True) is not True:raise ValueError('総量下限は常に適用します。')
    keep=True
    history = data.get('history')
    if not isinstance(history, list) or len(history) != round_done:
        raise ValueError('確定済み配送回の履歴を確認してください')
    stock, fleet, actual = depot_stock, initial_fleet, list(initial)
    for j, entry in enumerate(history, 1):
        if not isinstance(entry, dict) or entry.get('round') != j:
            raise ValueError('配送確定の順序を確認してください')
        amounts = entry.get('qty')
        if not isinstance(amounts, list) or len(amounts) != 6:
            raise ValueError('確定済み配送量を確認してください')
        amounts = vector(amounts,'確定配送量',0,10000,True)
        if 'orders' in entry:
            settle(dict(**({'targets':entry['targetsAtConfirmation']} if entry.get('targetsAtConfirmation') is not None else {}),stock=stock,fleet=fleet,capacity=cap,demand=entry.get('demand',list(DEMAND)),received=actual,qty=amounts,travel=entry.get('travel',DEFAULT_TRAVEL),orders=entry['orders'],minutes=entry.get('minutes')))
        else:
            # Legacy scenario record compatibility. New UI sends actual orders.
            if any(q>max(0,d-r) for q,d,r in zip(amounts,entry.get('demand',list(DEMAND)),actual)):raise ValueError('確定配送量が受入余地を超えています')
        total = sum(amounts)
        if not 0 <= total <= min(stock, fleet*cap):
            raise ValueError('確定済み配送量が在庫・積載容量の条件を満たしていません')
        stock -= total
        actual = [a+b for a,b in zip(actual,amounts)]
        if j < round_done:
            stock += num(entry.get('replenishment',0), '前回の追加補給量', 0, 1000, True)
            fleet += num(entry.get('additionalVehicles',0), '前回の車両増減数', -10, 10, True)
            if not 1<=fleet<=10: raise ValueError('確定済み配送の車両数は1～10台です')
    if actual != recv: raise ValueError('配送確定履歴と累積配送量が一致しません')
    if not 0<=fleet + extra<=10: raise ValueError('変更後の車両数は0～10台です')
    priority = data.get('priority', DEFAULT_PRIORITY)
    if priority not in PRIORITIES: raise ValueError('優先基準を確認してください')
    state = defaults('six')
    state['allocationPolicy']=policy(data.get('allocationPolicy',TARGET_FIRST))
    state['sigmaStop'] = 5
    state['keep'] = keep
    state['round'] = round_done + 1
    state['rounds'] = max_rounds - round_done
    state['target'] = targets[0]
    state['targets'] = targets
    state['delta'] = num(data.get('delta',base['delta']), '配分の調整幅', 0, 100)
    state['hubs'][0]['stock'] = stock + refill
    state['hubs'][0]['vehicles'][0]['count'] = fleet + extra
    state['hubs'][0]['vehicles'][0]['capacity'] = cap
    state['vehicleCapacities'] = [cap]*(fleet + extra)
    state['travel']=travel
    for row, old, urgency, need in zip(state['shelters'], recv, gamma,demand):
        row['demand']=need
        row['received'] = old
        row['visited'] = bool(old)
        row['gamma'] = urgency
    stop=reason(stock+refill,recv,demand,fleet+extra,state['rounds'],cap=cap)
    return state, dict(throughRound=round_done, beforeDelivered=previous_total,
                       replenishment=refill, additionalVehicles=extra, vehicleCount=fleet+extra, stockAfter=state['hubs'][0]['stock'],
                       startRound=state['round'], remainingRounds=state['rounds'],maxRounds=max_rounds,capacity=cap,depotStock=depot_stock,initialFleet=initial_fleet,keep=keep,
                       allocationPolicy=state['allocationPolicy'],priority=priority,stopReason=stop,history=history,demand=demand,initialStock=initial,travel=travel,adoptAspiration=data.get('adoptAspiration',False) is True)


def choose(front, priority=DEFAULT_PRIORITY):
    return choose_plan(front, priority)


def run_replan(data):
    s, meta = build_replan_state(data)
    result = solve_exact(s)
    picked = choose(result['front'], meta['priority'])
    return dict(meta=meta, allocationPolicy=result['allocationPolicy'],targetQuota=result['targetQuota'],excessConstraintVerified=True, cap=result['cap'], p0=result['p0'], prime=result['prime'], recommended=result['recommended'], plan=picked, front=result['front'], candidateCount=len(result['front']),
                completeFront=bool(result.get('fullFront')), method=result.get('method', ''),
                plannedSimulation=True, targets=s['targets'])
