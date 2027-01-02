"""Rev32 §9 input restoration and actual solver/rolling worker checks."""
import sys,json,subprocess,math,os,time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
os.chdir(ROOT)
from example_replan import example_initial_defaults,build_initial_state,build_replan_state
from example_workflow import defaults
from reference_results import lookup,audit
from rolling_rev32 import DEFAULT_TRAVEL,settle,ex_post
from delivery_selection import choose_plan

BASE=example_initial_defaults()
assert BASE['demand']==[30,20,10,10,10,10]
assert BASE['initialStock']==[0]*6 and BASE['targets']==[50]*6
assert BASE['gamma']==[1,1.7,1,1,1,1.2]
assert BASE['xy']==[[2,1],[5,1],[1,4],[6,4],[2,7],[7,7]]
assert (BASE['depotStock'],BASE['initialFleet'],BASE['capacity'],BASE['maxRounds'],BASE['sigma'],BASE['delta'],BASE['replenishment'])==(40,2,10,3,5,.02,0)
S=build_initial_state({})
assert S==build_initial_state(BASE)
assert S['hubs'][0]['stock']==40 and S['vehicleCapacities']==[10,10]
assert S['targets']==[.5]*6 and S['keep']
assert [r['demand'] for r in S['shelters']]==BASE['demand']
assert [r['received'] for r in S['shelters']]==BASE['initialStock']
assert S['allocationPolicy']=='rev32'
assert DEFAULT_TRAVEL==[[2*(abs(x-u)+abs(y-v)) for u,v in [[0,0],*BASE['xy']]] for x,y in [[0,0],*BASE['xy']]]
def worker(kind,state):
    p=subprocess.run([sys.executable,str(ROOT/'example_job_worker.py')],input=json.dumps(dict(kind=kind,state=state)),capture_output=True,text=True,check=True,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
    o=json.loads(p.stdout)
    assert 'result' in o,o
    return o['result']
def confirm(plan,h,recv,stock):
    routes=[rt for rt in plan['routes'] if rt['round']==h]
    qty=[0]*6
    for rt in routes:
        assert 1<=rt['truck']<=2 and rt['total']<=10
        for st in rt['stops']:qty[st['id']-1]+=st['qty']
    assert 0<sum(qty)<=min(stock,20)
    orders=[next(([s['id'] for s in rt['stops']] for rt in routes if rt['truck']==i),[]) for i in (1,2)]
    a=settle(dict(stock=stock,fleet=2,capacity=10,demand=BASE['demand'],received=recv,qty=qty,travel=DEFAULT_TRAVEL,orders=orders))
    assert math.isclose(a['minutes'],max(rt['minutes'] for rt in routes))
    return dict(round=h,qty=qty,minutes=a['minutes'],orders=orders,demand=BASE['demand'],travel=DEFAULT_TRAVEL),[x+y for x,y in zip(recv,qty)],stock-sum(qty)
# The exact baseline Rev32 input and all six native urgency/tolerance settings still
# match the embedded certified reference. No added target-first constraint is used.
for gamma in ([1]*6,BASE['gamma']):
    for delta in (0,.02,.07):
        original=build_initial_state(dict(BASE,gamma=gamma,delta=delta,allocationPolicy='rev32'))
        assert lookup(original) is not None
initial=worker('initial',S);audit(S,initial)
assert initial['prime']['total']==40 and initial['allocationPolicy']=='rev32'
native=lookup(build_initial_state(dict(BASE,allocationPolicy='rev32')))
assert [(round(p['f2'],6),round(p['f3'],6)) for p in native['front']]==[(round(p['f2'],6),round(p['f3'],6)) for p in initial['front']]
for priority in ['time','urgency','balance']:
    r=initial; recv=[0]*6; stock=40; history=[]
    for h in (1,2,3):
        p=choose_plan(r['front'],priority)
        entry,recv,stock=confirm(p,h,recv,stock);history.append(entry)
        if h==3:break
        st,meta=build_replan_state(dict(BASE,throughRound=h,replenishment=0,additionalVehicles=0,received=recv,history=history,priority=priority))
        assert meta['stockAfter']==stock and meta['capacity']==10 and meta['vehicleCount']==2
        r=worker('rolling',dict(model=st,meta=meta))
        if r.get('stopped'):
            assert stock==0 and r['meta']['stopReason']=='stock_exhausted' and r['summary']['endStock']==0
            break
        assert r['allocationPolicy']=='rev32'
        history[-1].update(replenishment=0,additionalVehicles=0)
    summary=ex_post(history,BASE['demand'],[.5]*6,BASE['gamma'],stock,2,initial_stock=[0]*6,capacity=10)
    assert sum(recv)==40 and stock==0 and not summary['shortageAndSurplus']
    print(priority, 'rounds',[sum(x['qty']) for x in history], 'received',recv,'time',summary['F2ex'],'stop',summary['stopReason'],flush=True)
# Additional supply, when explicitly chosen, remains an option.
entry,recv,stock=confirm(choose_plan(initial['front'],'time'),1,[0]*6,40)
st,meta=build_replan_state(dict(BASE,throughRound=1,replenishment=9,additionalVehicles=0,received=recv,history=[entry],priority='time'))
assert st['hubs'][0]['stock']==stock+9
print('PASS original inputs, all 6 original reference conditions, real worker, rolling stops, optional replenishment')
