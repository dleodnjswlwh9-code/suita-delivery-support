"""Re-optimize remaining example deliveries after a selected completed planning round.

All quantities are integer boxes. Prior deliveries are assumed completed for the
scenario; this is not a dispatch confirmation or actual-arrival record.
"""
from example_workflow import defaults, num
from small_exact import solve_exact

DEMAND = (30, 20, 10, 10, 10, 10)
PRIORITIES = ('time', 'urgency', 'balance')


def build_replan_state(data):
    gamma = data.get('gamma')
    targets = data.get('targets')
    received = data.get('received')
    if not all(isinstance(x, list) and len(x) == 6 for x in (gamma, targets, received)):
        raise ValueError('避難所6か所の目標・緊急度・配送済量を確認してください')
    gamma = [num(v, '緊急度', 1, 10) for v in gamma]
    targets = [num(v, '目標配分率', 0, 95) / 100 for v in targets]
    recv = [num(v, '配送済量', 0, d, True) for v, d in zip(received, DEMAND)]
    previous_total = sum(recv)
    round_done = num(data.get('throughRound'), '再配分時点', 1, 2, True)
    refill = num(data.get('replenishment', 0), '追加補給量', 0, 1000, True)
    extra = num(data.get('additionalVehicles', 0), '追加車両数', 0, 8, True)
    history = data.get('history')
    if not isinstance(history, list) or len(history) != round_done:
        raise ValueError('確定済み配送回の履歴を確認してください')
    stock, fleet, actual = 40, 2, [0]*6
    for j, entry in enumerate(history, 1):
        if not isinstance(entry, dict) or entry.get('round') != j:
            raise ValueError('配送確定の順序を確認してください')
        amounts = entry.get('qty')
        if not isinstance(amounts, list) or len(amounts) != 6:
            raise ValueError('確定済み配送量を確認してください')
        amounts = [num(v, '確定配送量', 0, d, True) for v,d in zip(amounts, DEMAND)]
        total = sum(amounts)
        if not 0 < total <= min(stock, fleet*10):
            raise ValueError('確定済み配送量が在庫・積載容量の条件を満たしていません')
        stock -= total
        actual = [a+b for a,b in zip(actual,amounts)]
        if j < round_done:
            stock += num(entry.get('replenishment',0), '前回の追加補給量', 0, 1000, True)
            fleet += num(entry.get('additionalVehicles',0), '前回の追加車両数', 0, 8, True)
            if fleet > 10: raise ValueError('車両数は合計10台までです')
    if actual != recv: raise ValueError('配送確定履歴と累積配送量が一致しません')
    if fleet + extra > 10: raise ValueError('車両数は合計10台までです')
    priority = data.get('priority', 'time')
    if priority not in PRIORITIES: raise ValueError('優先基準を確認してください')
    state = defaults('six')
    state['sigmaStop'] = 5
    state['keep'] = True
    state['round'] = round_done + 1
    state['rounds'] = 3 - round_done
    state['target'] = targets[0]
    state['targets'] = targets
    state['delta'] = num(data.get('delta', .02), '配分の調整幅', 0, .5)
    state['hubs'][0]['stock'] = stock + refill
    state['hubs'][0]['vehicles'][0]['count'] = fleet + extra
    state['vehicleCapacities'] = [10]*(fleet + extra)
    for row, old, urgency in zip(state['shelters'], recv, gamma):
        row['received'] = old
        row['visited'] = bool(old)
        row['gamma'] = urgency
    if sum(max(0, d-r) for d, r in zip(DEMAND, recv)) == 0:
        raise ValueError('すべての避難所で必要量が満たされています')
    if state['hubs'][0]['stock'] < 1: raise ValueError('追加配送に使用できる物資がありません')
    return state, dict(throughRound=round_done, beforeDelivered=previous_total,
                       replenishment=refill, additionalVehicles=extra, vehicleCount=fleet+extra, stockAfter=state['hubs'][0]['stock'],
                       startRound=state['round'], remainingRounds=state['rounds'],
                       priority=priority)


def choose(front, priority):
    if not front: raise ValueError('新しい配送候補が見つかりませんでした')
    fastest = min(front, key=lambda p:(p['f2'], p['f3']))
    if priority == 'time': return fastest
    if priority == 'urgency': return min(front, key=lambda p:(p['f3'],p['f2']))
    shortlisted = [p for p in front if p['f2'] <= fastest['f2']+15+1e-8]
    return min(shortlisted, key=lambda p:(p['f3'],p['f2']))


def run_replan(data):
    s, meta = build_replan_state(data)
    result = solve_exact(s)
    picked = choose(result['front'], meta['priority'])
    return dict(meta=meta, plan=picked, front=result['front'], candidateCount=len(result['front']),
                completeFront=bool(result.get('fullFront')), method=result.get('method', ''),
                plannedSimulation=True, targets=s['targets'])
