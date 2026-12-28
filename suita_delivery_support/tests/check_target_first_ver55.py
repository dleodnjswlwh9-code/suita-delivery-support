"""End-to-end Flask/API verification of target-first policy and rolling persistence."""
import sys,uuid,math
sys.path.insert(0,'.')
from check_api_ver54 import call,job,client
from rolling_rev32 import DEFAULT_TRAVEL
from delivery_selection import choose_plan
from allocation_fairness import TARGET_FIRST

def run(body,refills,losses,expected):
    body=dict(body,clientId=uuid.uuid4().hex)
    # Deliberately omit allocationPolicy at initial stage to test the UI default.
    result=job('/api/rev32-example-recalculate',body)
    assert result.get('allocationPolicy')==TARGET_FIRST
    body['allocationPolicy']=TARGET_FIRST
    hist=[];stock=body['depotStock'];fleet=body['initialFleet'];recv=body['initialStock'][:]
    for h in range(1,4):
        if h==1:p=choose_plan(result['front'],'urgency')
        else:
            assert result['allocationPolicy']==TARGET_FIRST and result['meta']['allocationPolicy']==TARGET_FIRST
            p=result['plan']
        routes=[rt for rt in p['routes'] if rt['round']==h];qty=[0]*6
        for rt in routes:
            for st in rt['stops']:qty[st['id']-1]+=st['qty']
        order=[next(([st['id'] for st in rt['stops']] for rt in routes if rt['truck']==t),[]) for t in range(1,fleet+1)]
        actual=call('/api/example-settle',dict(stock=stock,fleet=fleet,capacity=body['capacity'],received=recv,demand=body['demand'],qty=qty,orders=order,travel=DEFAULT_TRAVEL))
        stock-=sum(qty);old=recv[:];recv=[x+y for x,y in zip(recv,qty)]
        quota=[math.ceil(a*d/100-1e-10) for a,d in zip(body['targets'],body['demand'])]
        assert all(r<=max(q,o) for r,q,o in zip(recv,quota,old)) or all(r>=q for r,q in zip(recv,quota))
        hist.append(dict(round=h,qty=qty,minutes=actual['minutes'],orders=order,demand=body['demand'],travel=DEFAULT_TRAVEL))
        if h<3:
            result=job('/api/rev32-example-replan',dict(body,throughRound=h,replenishment=refills[h-1],additionalVehicles=losses[h-1],received=recv,history=hist,priority='urgency'))
            hist[-1].update(replenishment=refills[h-1],additionalVehicles=losses[h-1])
            stock+=refills[h-1];fleet+=losses[h-1]
    r=call('/api/example-ex-post',dict(history=hist,demand=body['demand'],targets=[x/100 for x in body['targets']],gamma=body['gamma'],stock=stock,fleet=fleet,capacity=body['capacity'],initialStock=body['initialStock']))
    assert recv==expected and r['cumulative']==expected and not r['shortageAndSurplus'],r
    print('target-first final',r,flush=True)
    call('/api/rev32-example-recalculate',dict(body,allocationPolicy='invalid'),expected=(422,))
if __name__=='__main__':
    run(dict(demand=[30,20,10,10,10,10],targets=[55]*6,gamma=[1,1.7,1,1,1,1.2],initialStock=[0]*6,depotStock=37,initialFleet=4,capacity=8,delta=.02,sigma=5,keep=True),[3,3],[0,0],[14,9,5,5,5,5])
    run(dict(demand=[25,25,10,20,20,20],targets=[50]*6,gamma=[2,1.5,1.5,1.5,1.7,1.2],initialStock=[0]*6,depotStock=28,initialFleet=4,capacity=6,delta=0,sigma=5,keep=True),[1,3],[-1,0],[6,6,5,5,5,5])
    html=client.get('/matlab-comparison').get_data(as_text=True)
    assert all(x not in html for x in ('r55-allocation-policy','r55-fairness-result','r54-initial-comparison','r54-replan-comparison','従来方式（比較用）')) and 'matlab_comparison.js?v=56' in html
    print('Both rolling examples, default, invalid mode, and rendered template verified.')
