"""Rev32 certified MATLAB reference fronts; formula and route audits before reuse."""
import copy,json,math
from pathlib import Path
from functools import lru_cache
from rev32_metrics import evaluate
from delivery_selection import choose_plan
from allocation_fairness import policy, REV32, TARGET_FIRST, quota_for_state, allowed

@lru_cache(maxsize=1)
def archive():
    return json.loads((Path(__file__).parent/'data/matlab_reference.json').read_text(encoding='utf-8'))

def signature(s):
    return dict(mode=s['mode'], stock=s['hubs'][0]['stock'], round=s['round'], rounds=s['rounds'],
      capacity=s['hubs'][0]['vehicles'][0]['capacity'], minVisit=s['minVisit'], target=s['target'],
      delta=s['delta'], keep=s.get('keep',True), demand=[r['demand'] for r in s['shelters']],
      received=[r['received'] for r in s['shelters']], gamma=[r['gamma'] for r in s['shelters']],
      sigmaStop=s.get('sigmaStop',5))

def audit(s,result):
    cfg=signature(s);d=cfg['demand'];K=len(d);a=cfg['target'];recv=cfg['received'];gamma=cfg['gamma'];L=cfg['rounds'];sigma=cfg['sigmaStop'];sigma0=s.get('sigma0',5);unl=s.get('beta',.1)*s.get('boxUnits',5)
    a=s.get("targets",[a]*K);w=[1/(1-x) for x in a];active=[k for k in range(K) if d[k]-recv[k]>=cfg["minVisit"]]
    fair=policy(s.get("allocationPolicy",REV32))==TARGET_FIRST
    quota=quota_for_state(a,d,recv,cfg["minVisit"])
    xy=[(0,0)]+[(r['x'],r['y']) for r in s['shelters']]
    def travel(i,j):
        return s['travel'][i][j] if 'travel' in s else 2*(abs(xy[i][0]-xy[j][0])+abs(xy[i][1]-xy[j][1]))
    def check(x,y,tag):
        if not math.isclose(x,y,rel_tol=0,abs_tol=1e-6):raise ValueError(f'rev32 {tag}: {x} != {y}')
    caps=s.get('vehicleCapacities',[cfg['capacity']]*2)
    for point in result['front']:
        horizon=range(s['round'],s['round']+L)
        route_keys=[(x['round'],x['truck']) for x in point['routes']]
        if len(route_keys)!=len(set(route_keys)) or any(r not in horizon or not isinstance(v,int) or not 1<=v<=len(caps) for r,v in route_keys):raise ValueError('rev32 invalid or duplicate truck/round')
        used=sorted({r for r,v in route_keys})
        if used and used!=list(range(s['round'],max(used)+1)):raise ValueError('rev32 used rounds not contiguous')
        cum=list(recv); f2=0; Ms=[];visit_total=0;events=[];quantities=[];drive=0.
        for r in range(L):
            seen=set();max_time=0;round_qty=[0]*K
            for route in [x for x in point['routes'] if x['round']==s['round']+r]:
                ids=[t['id'] for t in route['stops']]; nodes=[0]+ids+[0]; load=sum(t['qty'] for t in route['stops'])
                if not ids or len(ids)!=len(set(ids)) or any(not isinstance(i,int) or not 1<=i<=K or i in seen for i in ids) or load>caps[route['truck']-1] or any(not isinstance(t['qty'],int) or t['qty']<cfg['minVisit'] for t in route['stops']):raise ValueError('rev32 route constraints failed')
                check(load,route.get('total',load),'route load')
                seen.update(ids);visit_total+=len(ids)
                minute=sigma0+sigma*len(ids)+sum(travel(i,j) for i,j in zip(nodes,nodes[1:]))+unl*load
                check(minute,route['minutes'],'vehicle time');max_time=max(max_time,minute)
                clock=f2+sigma0;prev=0
                for t in route['stops']:
                    k=t['id'];q=t['qty'];dt=travel(prev,k);drive+=dt;clock+=dt+sigma+unl*q;events.append((clock,k-1,q));cum[k-1]+=q;round_qty[k-1]+=q;prev=k
                drive+=travel(prev,0)
            check(max_time,point['roundTimes'][r],'round makespan')
            f2+=max_time;quantities.append(round_qty)
            check(sum(cum),sum(recv)+sum(point['allocation']) if r==L-1 else sum(cum),'total delivered')
            for k in range(K):check(cum[k]/d[k],point['coverage'][r][k],'coverage')
            if fair and not allowed(cum,quota,recv):raise ValueError('目標優先配分条件違反')
            if r<L-1:Ms.append(max((gamma[k]*w[k]*max(0,a[k]-cum[k]/d[k]) for k in active),default=0.))
        U=sum(w[k]*max(0,a[k]-cum[k]/d[k]) for k in active)
        f3=sum(Ms)+L*U
        shared=evaluate([dict(targetRate=a[k],stock=recv[k],demand=d[k],remaining=max(0,d[k]-recv[k]),urgency=gamma[k]) for k in range(K)],quantities,events,f2,drive,a[0],cfg['minVisit'],s['round'])
        check(shared['f3'],point['f3'],'shared F3')
        for key,metric in [('f3Sigma','f3s'),('totalTravelMinutes','travel'),('shortfallIntegral','D'),('drive','travel'),('timeDeficit','D')]:
            if key in point:check(point[key],shared[metric],key)
        point.update(f3Sigma=shared['f3s'],totalTravelMinutes=shared['travel'],shortfallIntegral=shared['D'])
        if 'finalAllocation' in point and point['finalAllocation']!=cum:raise ValueError('rev32 final boxes inconsistent')
        check(point['total'],sum(point['allocation']),'total boxes')
        if len(point['roundMaxShortfalls'])!=len(Ms):raise ValueError('rev32 number of intermediate terms')
        for actual,expected in zip(point['roundMaxShortfalls'],Ms):check(actual,expected,'round max shortage')
        check(f2,point['f2'],'F2');check(f3,point['f3'],'F3');check(U,point['terminalShortfall'],'terminal U')
        if visit_total!=point['stopCount']:raise ValueError('rev32 stop count inconsistent')
        if any(cum[k]>max(d[k],recv[k]) or (k in active and recv[k]==0 and cum[k]<cfg['minVisit']) for k in range(K)):raise ValueError('rev32 residual / mandatory constraints failed')
        if cfg['keep'] and sum(point['allocation'])!=result['prime']['total']:raise ValueError('rev32 P0 prime minimum failed')
        if point['f1']>result['cap']+1e-6:raise ValueError('rev32 F1 bound failed')
        if point['allocation']!=[cum[k]-recv[k] for k in range(K)] or sum(point['allocation'])>cfg['stock']:raise ValueError('rev32 total allocation invalid')
        raw=[w[k]*(a[k]-cum[k]/d[k]) for k in range(K)];f1=max(raw[k] for k in active)+.0001*sum(raw);check(f1,point['f1'],'F1')
    for a1,b1 in zip(result['front'],result['front'][1:]):
        if result.get('scoreGrid') and result.get('timeGrid'):
            sg,tg=result['scoreGrid'],result['timeGrid']
            good=round(a1['f2']*tg)<round(b1['f2']*tg) and round(a1['f3']*sg)>round(b1['f3']*sg)
        else:good=a1['f2']<b1['f2']-1e-8 and a1['f3']>b1['f3']+1e-8
        if not good:raise ValueError('not a strict Pareto front')
    recommended=choose_plan(result['front'])['id']
    if result['recommended']!=recommended:raise ValueError('recommendation differs')
    return result

def lookup(s):
    if s.get("allocationPolicy",REV32)!=REV32:return None
    sig=signature(s)
    if any(x!=sig["target"] for x in s.get("targets",[sig["target"]])):return None
    if [(r["x"],r["y"]) for r in s["shelters"]]!=[(2,1),(5,1),(1,4),(6,4),(2,7),(7,7)]:return None
    if s.get('sigma0',5)!=5 or s.get('beta',.1)*s.get('boxUnits',5)!=.5 or s.get('vehicleCapacities',[sig['capacity']]*2)!=[sig['capacity']]*2:return None
    if 'travel' in s:
        xy=[(0,0)]+[(r['x'],r['y']) for r in s['shelters']]
        expected=[[2*(abs(x[0]-y[0])+abs(x[1]-y[1])) for y in xy] for x in xy]
        if s['travel']!=expected:return None
    for entry in archive():
        if entry['config']==sig:
            result=copy.deepcopy(entry['result']);result['recommended']=choose_plan(result['front'])['id'];audit(s,result)
            result.update(shelters=copy.deepcopy(s['shelters']),round=s['round'],remainingRounds=s['rounds'],keep=s.get('keep',True),method='rev32 MATLAB 検証済み参照表（経路・F1・F2・F3を再検算）' if sig['sigmaStop']==5 else 'rev31 比較用参照表')
            return result
    return None

def for_display():
    entries=copy.deepcopy(archive())
    for e in entries:e['result']['recommended']=choose_plan(e['result']['front'])['id']
    return entries
