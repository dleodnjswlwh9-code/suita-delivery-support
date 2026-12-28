"""Test all 15 possible first/second Pareto-candidate paths, 3 default-priority runs, and refill UI logic."""
import sys,json,math,uuid,subprocess,re
from pathlib import Path
sys.path.insert(0,'.')
from check_api_ver54 import call,job,client
from small_exact import solve_exact
from example_replan import build_initial_state,build_replan_state
from delivery_selection import choose_plan
from reference_results import audit
from rolling_rev32 import DEFAULT_TRAVEL,settle
BASE=dict(demand=[30,20,15,10,10,10],targets=[60]*6,gamma=[1,1.7,1,1,1,1.2],initialStock=[0]*6,depotStock=37,initialFleet=4,capacity=8,delta=.02,sigma=5,keep=True,allocationPolicy='target_first')
ADD=[3,3]
RULES=['time','urgency','balance']
cache={}
def check(st):
    k=json.dumps(st,sort_keys=True)
    if k not in cache:
        r=solve_exact(st);audit(st,r)
        assert r.get('fullFront') and all(p.get('representativeCertified') for p in r['front'])
        cache[k]=r
    f=cache[k]['front']
    assert len(f)>=3
    assert all(x['f2']<y['f2'] and x['f3']>y['f3'] for x,y in zip(f,f[1:]))
    # Integer-exact quotas in the demonstration: never let any candidate, including
    # its future rounds, exceed 60% while another destination remains below goal.
    for p in f:
        for coverage in p['coverage']:
            assert max(coverage)<=.6+1e-10,(p['id'],coverage)
    return f
def confirm(p,h,received,stock,api=False):
    qty=[0]*6
    routes=[r for r in p['routes'] if r['round']==h]
    for rt in routes:
        for s in rt['stops']:qty[s['id']-1]+=s['qty']
    orders=[next(([s['id'] for s in rt['stops']] for rt in routes if rt['truck']==v),[]) for v in range(1,BASE['initialFleet']+1)]
    data=dict(stock=stock,fleet=BASE['initialFleet'],capacity=BASE['capacity'],demand=BASE['demand'],received=received,qty=qty,orders=orders,travel=DEFAULT_TRAVEL)
    actual=call('/api/example-settle',data) if api else settle(data)
    assert math.isclose(actual['minutes'],p['roundTimes'][0])
    cumulative=[a+c for a,c in zip(received,qty)]
    quota=[math.ceil(t*d/100-1e-10) for t,d in zip(BASE['targets'],BASE['demand'])]
    assert all(r<=max(q,o) for r,q,o in zip(cumulative,quota,received)) or all(r>=q for r,q in zip(cumulative,quota))
    assert all(r*100<=d*t for r,d,t in zip(cumulative,BASE['demand'],BASE['targets']))
    return dict(round=h,qty=qty,minutes=actual['minutes'],orders=orders,demand=BASE['demand'],travel=DEFAULT_TRAVEL),cumulative,stock-sum(qty)
def all_paths():
    first=check(build_initial_state(BASE));records=[]
    for p in first:
        hist1,recv1,stock1=confirm(p,1,BASE['initialStock'],BASE['depotStock'])
        st,_=build_replan_state(dict(BASE,throughRound=1,replenishment=ADD[0],additionalVehicles=0,received=recv1,history=[hist1],priority='urgency'))
        second=check(st);hist1.update(replenishment=ADD[0],additionalVehicles=0)
        for q in second:
            hist2,recv2,stock2=confirm(q,2,recv1,stock1+ADD[0])
            st,_=build_replan_state(dict(BASE,throughRound=2,replenishment=ADD[1],additionalVehicles=0,received=recv2,history=[hist1,hist2],priority='urgency'))
            third=check(st)
            for r in third:
                _,recv3,stock3=confirm(r,3,recv2,stock2+ADD[1])
                assert sum(recv3)-sum(BASE['initialStock'])+stock3==BASE['depotStock']+sum(ADD)
            records.append(dict(first=p['id'],second=q['id'],counts=[len(first),len(second),len(third)],first_policies=[pr for pr in RULES if choose_plan(first,pr)['id']==p['id']],second_policies=[pr for pr in RULES if choose_plan(second,pr)['id']==q['id']]))
    assert len(records)==15
    assert sum(len(r['first_policies'])*len(r['second_policies']) for r in records)==9
    print(json.dumps(records,ensure_ascii=False))
    print('All',len(records),'manual paths: minimum',min(r['counts'][2] for r in records),'third-round candidates')
    return records
def api_path(priority):
    body=dict(BASE,clientId=uuid.uuid4().hex)
    r=job('/api/rev32-example-recalculate',body)
    history=[];recv=BASE['initialStock'][:];stock=BASE['depotStock'];counts=[]
    for h in range(1,4):
        front=r['front'];counts.append(len(front))
        assert r.get('allocationPolicy')=='target_first' and len(front)>=3
        assert (r.get('fullFront') if h==1 else r.get('completeFront'))
        assert all(p.get('representativeCertified') for p in front)
        p=choose_plan(front,priority)
        if h>1:assert p['id']==r['plan']['id']
        entry,recv,stock=confirm(p,h,recv,stock,api=True);history.append(entry)
        if h<3:
            add=ADD[h-1]
            r=job('/api/rev32-example-replan',dict(body,throughRound=h,replenishment=add,additionalVehicles=0,received=recv,history=history,priority=priority))
            history[-1].update(replenishment=add,additionalVehicles=0);stock+=add
    summary=call('/api/example-ex-post',dict(history=history,demand=BASE['demand'],targets=[.60]*6,gamma=BASE['gamma'],stock=stock,fleet=4,capacity=8,initialStock=[0]*6))
    assert counts=={'time':[3,4,7],'urgency':[3,6,7],'balance':[3,4,7]}[priority]
    assert sum(recv)==43 and stock==0 and not summary['shortageAndSurplus'],summary
    assert recv=={'time':[15,8,8,4,4,4],'urgency':[12,8,6,6,6,5],'balance':[13,9,9,4,4,4]}[priority]
    print(priority,counts,'final',recv,'F2',summary['F2ex'],'F3',summary['F3ex'],'remaining',stock)
def frontend():
    js=Path('static/matlab_comparison.js').read_text()
    consts='\n'.join(re.findall(r'const (?:DEFAULT_REPLENISHMENT|FINAL_ROUND_REPLENISHMENT)=\d+;',js))
    fn=re.search(r'function resetReplenishment\(\)\{.*?\n\}',js,re.S).group()
    node=consts+'\n'+fn+'''
const input={value:''}; const $=()=>input; let confirmed=[];
for (let n=0;n<=2;n++){confirmed=Array(n).fill({});resetReplenishment();if(input.value!==['3','3','3'][n])throw new Error('incorrect replenishment default');}
confirmed=[];resetReplenishment();if(input.value!=='3')throw new Error('reset wrong');console.log('UI default 3 -> 3; reset 3')
'''
    # A direct function execution, not simply checking the JavaScript text.
    print(subprocess.check_output(['node','-e',node],text=True).strip())
    html=client.get('/matlab-comparison').get_data(as_text=True)
    assert 'matlab_comparison.js?v=57' in html
    assert 'id="r32-target-fixed" type="number" min="0" max="95" step="1" value="60"' in html
    assert 'const DEFAULT_DEMAND=[30,20,15,10,10,10];' in js and 'fixedTarget:60,' in js and 'targets:[60,60,60,60,60,60],' in js
if __name__=='__main__':
    frontend()
    all_paths()
    for pr in RULES:api_path(pr)
    print('ver57 candidate path checks passed')
