"""Fresh solver regression: original Rev32, including an above-target plan.
C073 uses the saved 2026-12-28 unrestricted 600-case verification input.
The deliberately failing allocation criterion is a research observation,
not a solver infeasibility. It must remain admissible in this release.
"""
import math, os, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
from example_replan import build_initial_state, build_replan_state, example_initial_defaults
from example_workflow import config
from reference_results import lookup, audit
from small_exact import solve_exact
from delivery_selection import choose_plan
from rolling_rev32 import DEFAULT_TRAVEL,settle,ex_post

base=example_initial_defaults()
def rejected(fn, *args):
    try: fn(*args)
    except ValueError: return
    raise AssertionError('an unsupported allocation policy was accepted')
rejected(build_initial_state,{'allocationPolicy':'target_first'})
rejected(config,{'allocationPolicy':'target_first'})
rejected(solve_exact,dict(build_initial_state({}),allocationPolicy='target_first'))
rejected(lookup,dict(build_initial_state({}),allocationPolicy='target_first'))
n=0
for gamma in ([1]*6,base['gamma']):
    for delta in (0,.02,.07):
        s=build_initial_state(dict(gamma=gamma,delta=delta))
        t=time.monotonic(); p=solve_exact(s); audit(s,p); r=lookup(s)
        for k in ('f2','f3','f3Sigma','totalTravelMinutes','shortfallIntegral'):
            assert len(p['front'])==len(r['front']) and all(
                math.isclose(x[k],y[k],abs_tol=1e-6,rel_tol=0)
                for x,y in zip(p['front'],r['front'])),(k,delta,gamma)
        for k in ('time','urgency','balance'):
            assert choose_plan(p['front'],k)['id']==choose_plan(r['front'],k)['id']
        assert p['fullFront'] and p['allocationPolicy']=='rev32'
        n+=len(p['front'])
        print('native reference',gamma,delta,'points',len(p['front']),
              'seconds',round(time.monotonic()-t,3),flush=True)
print('native reference points',n,flush=True)

# Alternate input C073 (not the original default). No custom policy supplied.
body=dict(demand=[25,15,10,20,15,20],targets=[50]*6,gamma=[1]*6,
          initialStock=[0,0,1,0,0,1],depotStock=40,initialFleet=2,capacity=8,
          delta=0,sigma=5,keep=True)
start=build_initial_state(body); initial=solve_exact(start);audit(start,initial)
assert initial['allocationPolicy']=='rev32'
for priority,expected_time,expected_f3 in [('time',151.5,4.84),('urgency',232.5,4.1),('balance',177,4.466666666666667)]:
    history=[];recv=body['initialStock'][:];stock=body['depotStock'];r=initial
    for h in (1,2,3):
        p=choose_plan(r['front'],priority)
        routes=[rt for rt in p['routes'] if rt['round']==h]
        qty=[0]*6
        for rt in routes:
            for q in rt['stops']:qty[q['id']-1]+=q['qty']
        orders=[next(([q['id'] for q in rt['stops']] for rt in routes if rt['truck']==i),[]) for i in (1,2)]
        a=settle(dict(stock=stock,fleet=2,capacity=8,demand=body['demand'],received=recv,
                      qty=qty,travel=DEFAULT_TRAVEL,orders=orders))
        recv=[x+y for x,y in zip(recv,qty)]; stock-=sum(qty)
        history.append(dict(round=h,qty=qty,minutes=a['minutes'],orders=orders,
                            demand=body['demand'],travel=DEFAULT_TRAVEL))
        if h==3:break
        add=[2,1][h-1]
        req=dict(body,throughRound=h,replenishment=add,additionalVehicles=0,
                 received=recv,history=history,priority=priority)
        rejected(build_replan_state,dict(req,allocationPolicy='target_first'))
        s,meta=build_replan_state(req)
        assert meta['allocationPolicy']=='rev32' and meta['stockAfter']==stock+add
        r=solve_exact(s);audit(s,r)
        history[-1].update(replenishment=add,additionalVehicles=0);stock+=add
    summary=ex_post(history,body['demand'],[.5]*6,body['gamma'],stock,2,
                    initial_stock=body['initialStock'],capacity=8)
    assert recv==[10,6,7,8,6,8] and stock==0
    assert math.isclose(summary['F2ex'],expected_time,abs_tol=1e-6)
    assert math.isclose(summary['F3ex'],expected_f3,abs_tol=1e-6)
    quotas=[math.ceil(x*.5) for x in body['demand']]
    assert any(x>q for x,q in zip(recv,quotas)) and any(x<q for x,q in zip(recv,quotas))
    print('C073',priority,recv,summary['F2ex'],summary['F3ex'],flush=True)
print('PASS: original Rev32 limits and ranking; no added target-ceiling constraint')
