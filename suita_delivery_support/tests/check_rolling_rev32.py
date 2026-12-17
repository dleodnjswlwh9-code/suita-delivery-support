import csv,sys,re,time,json
sys.path.insert(0,'.')
from example_workflow import defaults
from reference_results import lookup,audit,archive
from example_replan import choose
from small_exact import solve_exact
from rolling_rev32 import ex_post,DEFAULT_TRAVEL,aspiration,settle
from collections import defaultdict
from pathlib import Path
base=str(Path(sys.argv[1])/'matlab_code'/'results'/'sigmaS5'/'rolling_cases')+'/'
def vec(s):return list(map(int,re.findall(r'\d+',s)))
def key(row):return tuple(row[x] for x in ['setting','scenario','rule'])
rounds=defaultdict(list);fronts=defaultdict(list)
for r in csv.DictReader(open(base+'rounds.csv')):rounds[key(r)].append(r)
for r in csv.DictReader(open(base+'fronts.csv')):fronts[key(r)+(int(r['h']),)].append(r)
errs=[];num=0;npoints=0;rep=0;time0=time.monotonic();dur=[]
for summary in csv.DictReader(open(base+'summary.csv')):
    k=key(summary);history=[]
    if summary['status']!='ok':continue
    for row in rounds[k]:
        h=int(row['h']);s=defaults();s.update(round=h,rounds=4-h,delta=0,targets=[.5]*6);s['hubs'][0]['stock']=int(row['startStock'])
        recv=vec(row['startCumulative']);demand=vec(row['demand']);g=[1]*6 if k[0]=='uniform' else [1,1.7,1,1,1,1.2]
        for q,v,d,g0 in zip(s['shelters'],recv,demand,g):q.update(received=v,demand=d,gamma=g0,visited=v>0)
        if h>=2 and k[1] in ('A','ACD'):s['travel']=[[v*(2 if (i in (1,2) or j in (1,2)) else 1) for j,v in enumerate(r)] for i,r in enumerate(DEFAULT_TRAVEL)]
        start=time.monotonic();res=lookup(s) if h==1 else solve_exact(s);dur.append(time.monotonic()-start)
        if res is None:errs.append((k,h,'lookup missing'));continue
        audit(s,res);f=res['front'];ref=fronts[k+(h,)];num+=1;npoints+=len(f)
        if len(f)!=len(ref) or any(abs(p['f2']-float(q['F2']))>1e-6 or abs(p['f3']-float(q['F3']))>1e-6 for p,q in zip(f,ref)):errs.append((k,h,'front',[(p['f2'],p['f3']) for p in f],[(q['F2'],q['F3']) for q in ref]))
        if any(abs(p['f3Sigma']-float(q['F3Sigma']))>1e-6 or abs(p['totalTravelMinutes']-float(q['travel']))>1e-6 for p,q in zip(f,ref)):errs.append((k,h,'secondary'))
        p=choose(f,{'minF2':'time','minF3':'urgency','balanced':'balanced'}[k[2]])
        qty=[0]*6
        for rt in p['routes']:
            if rt['round']==h:
                for stop in rt['stops']:qty[stop['id']-1]+=stop['qty']
        if qty!=vec(row['plannedRound']) or abs(p['roundTimes'][0]-float(row['minutes']))>1e-6:errs.append((k,h,'representative',qty,vec(row['plannedRound']),p['roundTimes'][0],row['minutes']))
        else:rep+=1
        history.append(dict(qty=vec(row['actualRound']),minutes=float(row['minutes'])))
    report=ex_post(history,vec(summary['demand']),[.5]*6,g,int(summary['endStock']),2)
    if abs(report['F2ex']-float(summary['F2ex']))>1e-6 or abs(report['F3ex']-float(summary['F3ex']))>1e-6 or report['stopReason']!=summary['stopReason']:errs.append((k,'expost',report,summary['F2ex'],summary['F3ex'],summary['stopReason']))
print('stages',num,'points',npoints,'rep',rep,'duration',time.monotonic()-time0,'max',max(dur),'errors',len(errs));print(*errs,sep='\n')

if errs: raise SystemExit(1)
