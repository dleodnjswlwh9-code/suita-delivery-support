"""Check Python/JavaScript decision agreement and reject corrupted candidates."""
import sys,json,subprocess,copy,random
sys.path.insert(0,'.')
from delivery_selection import choose_plan
from reference_results import archive,lookup,audit
from example_workflow import defaults
from rolling_rev32 import reason,settle,DEFAULT_TRAVEL
random.seed(32)
fronts=[x['result']['front'] for x in archive()]
fronts += [[{'id':i+1,'f2':v,'f3':g} for i,(v,g) in enumerate(zip(sorted(random.sample(range(20,200),n)),sorted(random.sample(range(1,100),n),reverse=True)))] for n in range(1,20)]
fronts += [[{'id':1,'f2':10,'f3':1},{'id':2,'f2':10,'f3':1}],[{'id':1,'f2':10,'f3':2},{'id':2,'f2':10,'f3':1}]]
priorities=['time','urgency','balance','balanced']
expected=[[choose_plan(f,p)['id'] for p in priorities] for f in fronts]
js="const fs=require('fs'),S=require('./static/delivery_selection.js');const d=JSON.parse(fs.readFileSync(0,'utf8'));console.log(JSON.stringify(d.fronts.map(f=>d.priorities.map(p=>S.choose(f,p).id))))"
actual=json.loads(subprocess.check_output(['node','-e',js],input=json.dumps(dict(fronts=fronts,priorities=priorities)),text=True))
assert actual==expected
n=len(fronts)*len(priorities);print(n,'Python-JS selection comparisons passed')
s=defaults('six');r=lookup(s);assert r
def corrupt(fn):
    q=copy.deepcopy(r);fn(q['front'][0])
    try:audit(s,q)
    except (ValueError,IndexError):return
    raise AssertionError('corruption not rejected')
for f in [lambda p:p['routes'].append(copy.deepcopy(p['routes'][0])),lambda p:p['routes'][0]['stops'].append(copy.deepcopy(p['routes'][0]['stops'][0])),lambda p:p['routes'][0].update(truck=88),lambda p:p['routes'][0].update(round=9),lambda p:p.update(terminalShortfall=p['terminalShortfall']+1),lambda p:p.update(f2=p['f2']+1),lambda p:p.update(f3=p['f3']+1),lambda p:p.update(totalTravelMinutes=p['totalTravelMinutes']+1),lambda p:p.update(shortfallIntegral=p['shortfallIntegral']+1),lambda p:p.update(finalAllocation=[100]*6),lambda p:p.update(total=100),lambda p:p.update(f1=p['f1']-1)]:
    corrupt(f)
print('12 intentionally corrupted candidates rejected')
for vals,exp in [
((0,[0]*6,[30,20,10,10,10,10],4,2),'stock_exhausted'),
((4,[0]*6,[30,20,10,10,10,10],4,2),'required_visits_infeasible'),
((40,[0]*6,[30,20,10,10,10,10],0,2),'no_vehicle'),
((40,[30,20,10,10,10,10],[30,20,10,10,10,10],4,2),'no_active'),
((40,[0]*6,[30,20,10,10,10,10],4,0),'horizon')]:
    assert reason(*vals)==exp
print('5 stop conditions passed')
