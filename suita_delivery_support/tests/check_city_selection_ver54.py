import sys
sys.path.insert(0,'.')
from p2_kit_optimizer import optimize_p2_kit
from delivery_selection import choose_plan
s=[dict(name=f'テスト避難所{i+1}',demandKits=d,stockKits=0,lat=34.77+.004*i,lng=135.51+.003*i,urgency=g) for i,(d,g) in enumerate(zip([30,20,10,10,10,10],[1,1.7,1,1,1,1.2]))]
data=dict(targetRate=.55,totalKits=43,truckCount=4,maxRounds=3,minKits=1,p2DeltaF1=.02,shelters=s)
r=optimize_p2_kit(data)
print('result keys',list(r),flush=True)
print('city algorithm revision',r.get('p2AlgorithmRevision'),flush=True)
for key in r:
 if 'candidate' in key.lower() or 'recommend' in key.lower():
  val=r[key];print(key,len(val) if isinstance(val,list) else str(val)[:220],flush=True)
c=r['p2Alternatives']
assert c,'candidate list not found'
q=choose_plan(c,time_key='selectionF2',shortage_key='selectionF3')
print('recommended',q['candidateId'],'returned',r.get('recommendedId'),flush=True)
assert q['candidateId']==r.get('recommendedId')
