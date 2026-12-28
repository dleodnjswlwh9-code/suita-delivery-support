"""Fresh exact calculations for all archived configurations (not a lookup test)."""
import sys,time,math
sys.path.insert(0,'.')
from reference_results import archive,lookup,audit
from small_exact import solve_exact
from example_workflow import defaults

n=0;st=time.monotonic();errors=[]
for e in archive():
    c=e['config'];s=defaults(c['mode'])
    s.update({k:c[k] for k in ('round','rounds','delta','target','sigmaStop','minVisit','keep')}, targets=[c['target']]*6)
    s['hubs'][0]['stock']=c['stock']
    for v in s['hubs'][0]['vehicles']:v['capacity']=c['capacity']
    for q,d,r,g in zip(s['shelters'],c['demand'],c['received'],c['gamma']):q.update(demand=d,received=r,gamma=g,visited=r>0)
    res=solve_exact(s);audit(s,res);ref=lookup(s)
    f=res['front'];r=ref['front'];n+=len(f)
    diff=[]
    if len(f)!=len(r):diff.append('count')
    for k in ('f2','f3','f3Sigma','totalTravelMinutes','shortfallIntegral'):
        if any(not math.isclose(a[k],b[k],abs_tol=1e-6,rel_tol=0) for a,b in zip(f,r)):diff.append(k)
    if diff:errors.append((c['sigmaStop'],c['delta'],c['gamma'],diff))
    print(c['sigmaStop'],c['delta'],c['gamma'],len(f),diff,flush=True)
print('points',n,'seconds',time.monotonic()-st,'errors',errors,flush=True)
if errors:raise SystemExit(1)
