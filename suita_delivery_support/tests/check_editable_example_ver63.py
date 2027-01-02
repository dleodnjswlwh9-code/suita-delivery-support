"""Actual API/worker regression: editable inputs, fleet changes and a four-round horizon."""
import sys,time,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));os.chdir(ROOT)
from app import app
from example_replan import example_initial_defaults,build_initial_state
from rolling_rev32 import DEFAULT_TRAVEL
from reference_results import lookup
C=app.test_client()
B=example_initial_defaults()
assert (B['depotStock'],B['initialFleet'],B['capacity'],B['maxRounds'])==(40,2,10,3)
assert lookup(build_initial_state({}))
def request(path,body):
    r=C.post(path,json=body)
    assert r.status_code<300,(r.status_code,r.json)
    return r.json
def job(path,body):
    answer=request(path,dict(body,clientId='ver63-editable-test-owner'))
    t=time.monotonic()
    while True:
        p=C.get('/api/p2-job/'+answer['jobId']).json
        if p['status']=='done':
            print('solved',path,round(time.monotonic()-t,2),'sec',flush=True)
            return p['result']
        assert p['status']=='working',p
        if time.monotonic()-t>90:raise AssertionError('Test job >90 sec')
        time.sleep(.2)
def confirm(p,h,stock,fleet,capacity,recv,demand):
    routes=[r for r in p['routes'] if r['round']==h]
    qty=[0]*6
    for r in routes:
        assert r['truck']<=fleet and r['total']<=capacity
        for s in r['stops']:qty[s['id']-1]+=s['qty']
    orders=[next(([s['id'] for s in r['stops']] for r in routes if r['truck']==v),[]) for v in range(1,fleet+1)]
    assert 0<sum(qty)<=min(stock,fleet*capacity)
    a=request('/api/example-settle',dict(stock=stock,fleet=fleet,capacity=capacity,demand=demand,travel=DEFAULT_TRAVEL,received=recv,qty=qty,orders=orders))
    assert a['fleet']==fleet and a['capacity']==capacity
    return dict(a,round=h),[a+b for a,b in zip(recv,qty)],stock-sum(qty)
# Three active shelters, three already fully stocked. This small instance requires
# four real rounds with the selected fleet/stock limits, including +1 then -1.
body=dict(B,demand=[4,4,4,1,1,1],initialStock=[0,0,0,1,1,1],depotStock=6,initialFleet=1,capacity=1,maxRounds=4,priority='time',travel=DEFAULT_TRAVEL,adoptAspiration=False)
model=build_initial_state(body)
assert model['rounds']==4 and model['vehicleCapacities']==[1] and model['hubs'][0]['stock']==6
r=job('/api/rev32-example-recalculate',body)
assert r['remainingRounds']==4
assert len(r['front'][0]['coverage'])==4
history=[];recv=list(body['initialStock']);stock=6;fleet=1
plan=r['front'][0]
for h,change in [(1,None),(2,1),(3,-1),(4,0)]:
    if change is not None:
        result=job('/api/rev32-example-replan',dict(body,throughRound=h-1,received=recv,history=history,replenishment=0,additionalVehicles=change))
        assert not result.get('stopped'),result
        assert result['meta']['vehicleCount']==fleet+change and result['meta']['remainingRounds']==5-h and result['meta']['maxRounds']==4
        history[-1].update(replenishment=0,additionalVehicles=change)
        fleet+=change
        plan=result['plan']
    row,recv,stock=confirm(plan,h,stock,fleet,body['capacity'],recv,body['demand'])
    history.append(row)
    print('round',h,'fleet',fleet,'boxes',sum(row['qty']),'remaining stock',stock,flush=True)
assert [r['fleet'] for r in history]==[1,2,1,1]
summary=request('/api/example-ex-post',dict(history=history,demand=body['demand'],initialStock=body['initialStock'],targets=[.5]*6,gamma=body['gamma'],stock=stock,fleet=fleet,capacity=1,maxRounds=4))
assert summary['executedRounds']==4 and summary['stopReason']=='horizon'
assert C.post('/api/rev32-example-replan',json=dict(body,throughRound=4,received=recv,history=history,additionalVehicles=0,clientId='ver63-editable-test-owner')).status_code==422
for bad in [0,7,1.5]:
    assert C.post('/api/rev32-example-recalculate',json=dict(body,maxRounds=bad,clientId='ver63-editable-test-owner')).status_code==422
assert C.post('/api/rev32-example-recalculate',json=dict(body,demand=[1]*7,clientId='ver63-editable-test-owner')).status_code==422
# Confirm 1-round horizon also works with newly edited capacity.
short=dict(body,depotStock=3,initialFleet=2,capacity=3,maxRounds=1)
r=job('/api/rev32-example-recalculate',short)
assert r['remainingRounds']==1 and all(len(p['coverage'])==1 for p in r['front'])
print('PASS original reference, editable inputs, 1/4-round horizons, actual +1/-1 fleet, settlement, final evaluation, input rejection.')
