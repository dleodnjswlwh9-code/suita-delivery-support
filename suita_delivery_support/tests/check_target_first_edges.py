"""Target-first edge cases: preserve physical constraints, prior receipts and stock use."""
import sys,math
sys.path.insert(0,'.')
from example_workflow import defaults
from small_exact import solve_exact
from reference_results import audit
from allocation_fairness import quota_for_state,allowed

def test(label,dem,recv,tar,stock,cap=8,fleet=4,rounds=1,mn=1):
    s=defaults('six');s.update(allocationPolicy='target_first',target=tar[0],targets=tar,rounds=rounds,vehicleCapacities=[cap]*fleet,minVisit=mn,delta=.02)
    s['hubs'][0]['stock']=stock
    for r,d,b in zip(s['shelters'],dem,recv):r.update(demand=d,received=b,visited=b>0)
    r=solve_exact(s);audit(s,r)
    assert r['fullFront']
    q=quota_for_state(tar,dem,recv,mn)
    for p in r['front']:
        for cov in p['coverage']:assert allowed([round(x*d) for x,d in zip(cov,dem)],q,recv)
    print(label,'volume',r['prime']['total'],'quota',q,'final choices',[p['finalAllocation'] for p in r['front']],flush=True)
    return r

if __name__=='__main__':
    r=test('all goals met; use surplus',[10]*6,[5]*6,[.5]*6,12)
    assert r['prime']['total']==12
    r=test('goals and excess achievable in same round',[10]*6,[4]*6,[.5]*6,12)
    assert r['prime']['total']==12 and all(min(p['finalAllocation'])>=5 for p in r['front'])
    r=test('past excess from demand decrease retained; no new excess',[10]*6,[8,2,2,2,2,2],[.5]*6,6)
    assert all(p['finalAllocation'][0]==8 for p in r['front'])
    r=test('different targets and indivisible boxes',[11,13,15,17,19,21],[1]*6,[.45,.5,.55,.6,.65,.7],15)
    assert r['prime']['total']==15
    r=test('min-visit larger than a target gap',[10]*6,[4]*6,[.5]*6,12,cap=10,mn=2)
    assert r['prime']['total']==12
    r=test('zero target still respects first-visit minimum',[10]*6,[0]*6,[0]*6,12)
    assert r['prime']['total']==12
    print('6 edge cases passed')
