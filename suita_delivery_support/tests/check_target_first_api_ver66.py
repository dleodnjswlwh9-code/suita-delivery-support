"""End-to-end Flask /api checks with the official roster and bundled 20km/h road matrix."""
import sys,time,json,uuid
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app import app
from allocation_fairness import allowed
from kit_planning import stock_to_kits
from example_replan import example_initial_defaults
from rolling_rev32 import DEFAULT_TRAVEL
from delivery_selection import choose_plan

c=app.test_client()
def request(path,data=None,expected=(200,202)):
    r=c.get(path) if data is None else c.post(path,json=data)
    assert r.status_code in expected,(path,r.status_code,r.get_json())
    return r.get_json()
def job(path,data,prefix='/api/p2-job/'):
    start=request(path,data)
    for _ in range(900):
        v=request(prefix+start['jobId'])
        if v['status']=='done':return v['result']
        assert v['status']=='working',v
        time.sleep(.1)
    raise TimeoutError(path)

def audit_city(r):
    assert r['p2AlgorithmRevision']==107 and r['excessConstraintVerified']
    for alt in r['p2Alternatives']+[r]:
        base=[v['stockKits'] for v in alt['shelters']];cum=base.copy();q=alt['targetQuota']
        for i in range(1,r['maxRounds']+1):
            for route in alt['routes']:
                if route['round']==i:
                    for stop in route['stops']:cum[stop['index']]+=stop['kits']
            assert allowed(cum,q,base)
    print('verified city',r['roadTimeSource'],len(r['shelters']),len(r['p2Alternatives']),r['deliveredKits'],flush=True)

if __name__=='__main__':
    for path in ['/','/model-validation','/matlab-comparison','/allocation','/p0','/plan','/routes','/replenishment','/results']:
        r=c.get(path,follow_redirects=True);assert r.status_code==200,(path,r.status_code)
    print('all page templates render',flush=True)
    body=example_initial_defaults()
    body.update(clientId=uuid.uuid4().hex,demand=[25,25,20,10,20,15],gamma=[1.7,1.5,2,1.7,1.2,2],delta=0)
    r=job('/api/rev32-example-recalculate',body)
    assert r['allocationPolicy']=='target_first' and r['excessConstraintVerified']
    stock=body['depotStock'];recv=body['initialStock'].copy();history=[]
    for h in range(1,4):
        plan=choose_plan(r['front'],'time')
        qty=[0]*6;orders=[[] for _ in range(body['initialFleet'])]
        for route in plan['routes']:
            if route['round']==h:
                orders[route['truck']-1]=[x['id'] for x in route['stops']]
                for x in route['stops']:qty[x['id']-1]+=x['qty']
        result=request('/api/example-settle',dict(stock=stock,fleet=2,capacity=10,demand=body['demand'],received=recv,targets=[.5]*6,qty=qty,orders=orders,travel=DEFAULT_TRAVEL))
        stock-=sum(qty);recv=[a+b for a,b in zip(recv,qty)]
        history.append(dict(result,round=h))
        if h<3:
            add=[4,5][h-1]
            r=job('/api/rev32-example-replan',dict(body,history=history,throughRound=h,received=recv,replenishment=add,additionalVehicles=0,priority='time'))
            history[-1].update(replenishment=add,additionalVehicles=0)
            stock+=add
        print('API example round',h,recv,flush=True)
    assert recv==[10,10,8,5,8,8]
    roster=json.load(open('data/allocation_shelters.json'))
    points=json.load(open('static/suita107_representatives.json'))['points']
    mapping={name:pt for pt in points for name in pt['memberNames']}
    # official coordinates, demand/stock from registry; selected 10 shelters.
    rows=[]
    for row in [r for r in roster if r['name'] in mapping][:10]:
        rows.append(dict(name=row['name'],lat=row['lat'],lng=row['lng'],demandKits=row['capacity'],stockKits=stock_to_kits(row['stock'])[0],urgency=1.0,targetRate=.6))
    dp=[dict(name=mapping[row['name']].get('name',row['name']),lat=mapping[row['name']]['lat'],lng=mapping[row['name']]['lng']) for row in rows]
    data=dict(shelters=rows,deliveryPoints=dp,totalKits=500,targetRate=.6,rho=.0001,truckCount=4,vehicles=[dict(capacityKg=2000,count=4)],maxRounds=3,minKits=3,hubStockKits=[250,250],vehicleHubCounts=[{'2t':2,'4t':0},{'2t':2,'4t':0}],roadMode='all',travelTimeMode='osm',p2DeltaF1=.02,p0MinimumKg=10,p0ModelMode='basic',p0MandatoryVisitPolicy='professor',p0MaxRounds=3)
    p1=request('/api/p1-kits',data);assert p1['allocationPolicy']=='target_first'
    p0=job('/api/p0-job',data,prefix='/api/p0-job/');assert p0['p0AlgorithmRevision']==86 and p0['excessConstraintVerified']
    a=job('/api/p2-kits',data);audit_city(a)
    cut=request('/api/rolling-simulate',dict(plan={k:v for k,v in a.items() if k!='p2Alternatives'},round=1))
    added=[60,40]
    data.update(shelters=[dict(row,stockKits=v['stockAfterKits']) for row,v in zip(rows,cut['shelters'])],totalKits=cut['remainingTotalKits']+sum(added),hubStockKits=[v+w for v,w in zip(cut['remainingHubStockKits'],added)],maxRounds=2,p0MaxRounds=2,truckCount=3,vehicles=[dict(capacityKg=2000,count=3)],vehicleHubCounts=[{'2t':2,'4t':0},{'2t':1,'4t':0}])
    r=job('/api/p2-kits',data);audit_city(r)
    print('PASS API: official 10 shelters, OSM 20km/h, two hubs, +100 kits, 4→3 trucks',flush=True)
