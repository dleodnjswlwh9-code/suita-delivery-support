"""Regression for the new constraint. Run from application root: python tests/check_target_first_ver66.py."""
import sys,time,json,copy
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from allocation_fairness import allowed,quota_for_state,assignment_ok
from example_replan import build_initial_state,build_replan_state,example_initial_defaults
from small_exact import solve_exact
from reference_results import audit
from delivery_selection import choose_plan
from rolling_rev32 import settle,DEFAULT_TRAVEL,upper_theta
from kit_planning import clean_input,solve_p1,KitInputError
from p0_kit_optimizer import optimize_p0_kits
from p2_kit_optimizer import optimize_p2_kit
from rolling_actual import simulate_through_round,confirm_round,ActualDeliveryError

def rolling(inputs,refills,priority):
    initial=build_initial_state(inputs); d=[r['demand'] for r in initial['shelters']]
    recv=[r['received'] for r in initial['shelters']]; b=recv.copy()
    targets=initial['targets']; quota=quota_for_state(targets,d)
    history=[]; stock=initial['hubs'][0]['stock']; fleet=len(initial['vehicleCapacities']); cap=initial['vehicleCapacities'][0]
    s=initial;counts=[]
    for h in range(1,1+initial['rounds']):
        if stock<=0:break
        r=solve_exact(s);audit(s,r);counts.append(len(r['front']))
        plan=choose_plan(r['front'],priority);qty=[0]*len(d);orders=[[] for _ in range(fleet)]
        for rt in plan['routes']:
            if rt['round']==h:
                orders[rt['truck']-1]=[p['id'] for p in rt['stops']]
                for p in rt['stops']:qty[p['id']-1]+=p['qty']
        prev=recv.copy()
        e=settle(dict(stock=stock,fleet=fleet,capacity=cap,demand=d,received=prev,targets=targets,qty=qty,orders=orders,travel=DEFAULT_TRAVEL))
        recv=[a+b for a,b in zip(recv,qty)];stock-=sum(qty)
        assert allowed(recv,quota,prev),(h,recv,quota,prev)
        history.append(dict(e,round=h))
        if h<initial['rounds']:
            add=refills[h-1]
            data=dict(example_initial_defaults(),**{})
            data.update(inputs,throughRound=h,history=history,received=recv,replenishment=add,additionalVehicles=0,priority=priority)
            data['allocationPolicy']='target_first'
            s,meta=build_replan_state(data)
            history[-1].update(replenishment=add,additionalVehicles=0)
            stock+=add
            if meta['stopReason']:break
    print('example',priority,'quota',quota,'final',recv,'plans',counts,'rounds',[h['qty'] for h in history],flush=True)
    return dict(final=recv,quota=quota,rounds=[h['qty'] for h in history],plans=counts,remainingStock=stock)

def city(rows,total,rate=.5,stocks=None,rounds=3,trucks=2):
    stocks=stocks or [total//2,total-total//2]
    return dict(targetRate=rate,totalKits=total,truckCount=trucks,maxRounds=rounds,minKits=1,p2DeltaF1=.02,shelters=rows,hubStockKits=stocks,vehicleHubCounts=[{'2t':trucks//2,'4t':0},{'2t':trucks-trucks//2,'4t':0}],vehicles=[{'capacityKg':2000,'count':trucks}])

def check_city(p):
    c=clean_input(p);p1=solve_p1(c);p0=optimize_p0_kits(p,clean=c,p1=p1)
    assert p0['feasible'] and p0['excessConstraintVerified'] and assignment_ok(c['rows'],p0['assignment'],c['rounds'])
    r=optimize_p2_kit(p,clean=c,p0_result=p0)
    assert r['allocationPolicy']=='target_first' and r['p2AlgorithmRevision']==107
    for cand in r['p2Alternatives']+[r]:
        assert cand['excessConstraintVerified']
        initial=[s['stockKits'] for s in cand['shelters']];q=[s['targetQuotaKits'] for s in cand['shelters']];cum=initial.copy()
        for j in range(1,p['maxRounds']+1):
            for rt in cand['routes']:
                if rt['round']==j:
                    for st in rt['stops']:cum[st['index']]+=st['kits']
            assert allowed(cum,q,initial),(cum,q)
    print('city',len(p['shelters']),'shelters',len(r['p2Alternatives']),'plans',r['targetQuota'],[s['stockKits']+s['deliveredKits'] for s in r['shelters']],flush=True)
    return r

if __name__=='__main__':
    results={}
    base=example_initial_defaults()
    assert (base['depotStock'],base['initialFleet'],base['capacity'],base['maxRounds'],base['targets'])==(40,2,10,3,[50]*6)
    r=solve_exact(build_initial_state({}));audit(build_initial_state({}),r)
    print('base',len(r['front']),'plans',r['prime']['total'],flush=True)
    results['base']={'plans':len(r['front']),'total':r['prime']['total']}
    # Conditions reproduced by the user's previous screenshot and archived three priorities.
    case=dict(demand=[25,25,20,10,20,15],gamma=[1.7,1.5,2,1.7,1.2,2],depotStock=40,delta=0,targets=[50]*6)
    results['slide']={p:rolling(case,[4,5],p) for p in ('time','urgency','balance')}
    for f in json.load(open(Path(__file__).with_name('target_first_reference_cases.json'))):
        results[f['case']]=rolling(f['inputs'],f['replenishments'],f['priority'])
    # distinguish necessary integer rounding, true excess, and immutable earlier excess.
    assert quota_for_state([.55],[10])==[6]
    assert allowed([6,4],[6,6],[0,0])
    assert not allowed([7,4],[6,6],[0,0])
    assert allowed([7,6],[6,6],[0,0])
    assert allowed([8,4],[6,6],[8,0])
    assert not allowed([9,4],[6,6],[8,0])
    roster=json.load(open('data/allocation_shelters.json'))
    rows=[dict(r,demandKits=d,stockKits=0,urgency=g) for r,d,g in zip(roster,[25,25,20,10,20,15],[1.7,1.5,2,1.7,1.2,2])]
    p=city(rows,49);r=check_city(p)
    cut=simulate_through_round(r,1); assert cut['excessConstraintObserved']
    p2=city([dict(row,stockKits=u['stockAfterKits']) for row,u in zip(rows,cut['shelters'])],cut['remainingTotalKits']+15,stocks=[cut['remainingHubStockKits'][0]+8,cut['remainingHubStockKits'][1]+7],rounds=2)
    r2=check_city(p2)
    assert all(s['stockKits']+s['deliveredKits']>=s['targetQuotaKits'] for s in r2['shelters'])
    assert any(s['stockKits']+s['deliveredKits']>s['targetQuotaKits'] for s in r2['shelters'])
    # Actual quantities may diverge from planned quantities. Keep them, report deviation.
    rt=copy.deepcopy(r2);qs=[0]*len(rows)
    for route in rt['routes']:
        if route['round']==1:
            for stop in route['stops']:qs[stop['index']]+=stop['kits']
    qactual=qs.copy()
    for i,row in enumerate(rt['shelters']):
        if row['stockKits']<row['targetQuotaKits'] and qactual[i]>0:qactual[i]=0;break
    actual=confirm_round(rt,1,qactual)
    assert actual['actualKits']==sum(qactual)
    print('actual partial',actual['excessConstraintObserved'],flush=True)
    old=copy.deepcopy(r);old.pop('allocationPolicy')
    try:simulate_through_round(old,1)
    except ActualDeliveryError:pass
    else:raise AssertionError('old result admitted')
    # Contradictory mandatory min visit cannot silently exceed a target.
    try:
        solve_p1(clean_input(dict(city([dict(rows[0],targetRate=0),dict(rows[1],targetRate=.9)],5),minKits=2)))
    except KitInputError:pass
    else:raise AssertionError('min delivery conflict not rejected')
    results['city']={'initialAlternatives':len(r['p2Alternatives']),'replanAlternatives':len(r2['p2Alternatives']),'actualPartialCompliant':actual['excessConstraintObserved']}
    Path('tests/target_first_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
    print('PASS',flush=True)
