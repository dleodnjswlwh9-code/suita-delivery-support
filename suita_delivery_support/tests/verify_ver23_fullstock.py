"""Reproduce the verified 4,000-kit default test with representative coordinates.
Run from the app root with scipy and numpy installed.
Uses proxy road time, not Google Maps API or certified global optimality.
"""
import json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(HERE))
from p2_kit_optimizer import optimize_p2_kit
rows=json.loads((HERE/'data/shelters.json').read_text(encoding='utf-8'))
representatives=json.loads((HERE/'static/suita107_representatives.json').read_text(encoding='utf-8'))
lookup={name:{'name':p['name'],'lat':p['lat'],'lng':p['lng']} for p in representatives['points'] for name in p['memberNames']}
assert len(rows)==123 and len(representatives['points'])==107 and len(lookup)==123
shelters=[dict(name=r['name'],demandKits=r['capacity'],stockKits=min(int((r.get('stock') or {}).get('retortRice',0))//3,int((r.get('stock') or {}).get('water500ml',0))//6),lat=r['lat'],lng=r['lng'],urgency=1.0) for r in rows]
data=dict(shelters=shelters,deliveryPoints=[lookup[r['name']] for r in rows],totalKits=4000,targetRate=.8,rho=.0001,minKits=3,maxRounds=5,truckCount=10,vehicles=[{'capacityKg':2000,'count':10},{'capacityKg':4000,'count':0}],hubStockKits=[2000,2000],vehicleHubCounts=[{'2t':5,'4t':0},{'2t':5,'4t':0}],maxRoundMinutes=360,maxTotalMinutes=1080,loadingParallel=[5,5],stopWorkMinutes=5,p0TimeLimitSec=10,p0MipGapPercent=.2,p0MinimumKg=13.5,p0MaxRounds=5,p0MandatoryVisitPolicy='professor',p0ModelMode='basic',requireAllStock=True,p2DeltaF1=.07,roadMode='all')
result=optimize_p2_kit(data)
assert result['deliveredKits']==4000,(result.get('deliveredKits'),result.get('p0PrimeRequiredKits'))
assert result['deliveryPointCount']==107
assert result['verifiedRouteConstraints'] and result['p0BoundSatisfied']
assert result['hubOutgoingKits']==[2000,2000]
assert result['f2Minutes']<=1080 and result['longestRoundMinutes']<=360
assert all(a['deliveredKits']==4000 and a['verifiedRouteConstraints'] and a['p0BoundSatisfied'] for a in result['p2Alternatives'])
print({k:result[k] for k in ('deliveredKits','hubOutgoingKits','f2Minutes','longestRoundMinutes','p2CandidateCount','assignmentMethod','p0PrimeModelStatus')})
print('PASS: 4000 人日分 all stock delivered, 107 representative locations, Δ=0.07')

# Regression: emulate a reduced MILP that returned the reported partial
# incumbent. No quantities or constraints are relaxed in the real P2 search.
from unittest.mock import patch
partial=dict(result['p0Prime'],totalKits=3391,fromP0=True,maxCertifiedReduced=False,status='test_partial_incumbent')
with patch('p2_kit_optimizer.optimize_p0prime_kits',return_value=partial):
    retry=optimize_p2_kit(data,p0_result=result['p0'])
assert retry['deliveredKits']==4000 and retry['p0BoundSatisfied'] and retry['verifiedRouteConstraints']
assert retry['hubOutgoingKits']==[2000,2000]
print('PASS: simulated P0-prime 3391 incumbent no longer blocks verified 4000 delivery', retry['assignmentMethod'],retry['f2Minutes'])
