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
    gamma = [num(v, '緊急度', .1, 10) for v in gamma]
    targets = [num(v, '目標配分率', 0, 95) / 100 for v in targets]
    recv = [num(v, '配送済量', 0, d, True) for v, d in zip(received, DEMAND)]
    previous_total = sum(recv)
    if previous_total > 40: raise ValueError('過去の配送量が在庫40箱を超えています')
    round_done = num(data.get('throughRound'), '再配分時点', 1, 3, True)
    refill = num(data.get('replenishment', 0), '追加補給量', 0, 1000, True)
    priority = data.get('priority', 'time')
    if priority not in PRIORITIES: raise ValueError('優先基準を確認してください')
    state = defaults('six')
    state['sigmaStop'] = 5
    state['keep'] = True
    state['round'] = round_done + 1
    state['rounds'] = max(1, 3 - round_done)  # If after 3rd, explicitly add 4th round.
    state['target'] = targets[0]
    state['targets'] = targets
    state['delta'] = num(data.get('delta', .02), '配分の調整幅', 0, .5)
    state['hubs'][0]['stock'] = 40 - previous_total + refill
    for row, old, urgency in zip(state['shelters'], recv, gamma):
        row['received'] = old
        row['visited'] = bool(old)
        row['gamma'] = urgency
    if sum(max(0, d-r) for d, r in zip(DEMAND, recv)) == 0:
        raise ValueError('すべての避難所で必要量が満たされています')
    if state['hubs'][0]['stock'] < 1: raise ValueError('追加配送に使用できる物資がありません')
    return state, dict(throughRound=round_done, beforeDelivered=previous_total,
                       replenishment=refill, stockAfter=state['hubs'][0]['stock'],
                       startRound=state['round'], remainingRounds=state['rounds'],
                       priority=priority)


def choose(front, priority):
    if not front: raise ValueError('新しい配送候補が見つかりませんでした')
    fastest = min(front, key=lambda p:(p['f2'], p['f3']))
    if priority == 'time': return fastest
    if priority == 'urgency': return min(front, key=lambda p:(p['f3'],p['f2']))
    shortlisted = [p for p in front if p['f2'] <= fastest['f2']+15+1e-8]
    return min(shortlisted, key=lambda p:(p['f3'],p['f2']))


def run_replan(data, seconds=60):
    s, meta = build_replan_state(data)
    result = solve_exact(s, seconds=seconds)
    picked = choose(result['front'], meta['priority'])
    return dict(meta=meta, plan=picked, candidateCount=len(result['front']),
                completeFront=bool(result.get('fullFront')), method=result.get('method', ''),
                plannedSimulation=True, targets=s['targets'])
