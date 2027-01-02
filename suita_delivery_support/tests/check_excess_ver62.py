import sys,os,csv,ast,json,math,time,subprocess
from pathlib import Path
p=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(p));os.chdir(p)
from example_replan import example_demo_presets,build_initial_state,build_replan_state
from reference_results import audit
from rolling_rev32 import settle,ex_post,DEFAULT_TRAVEL
from delivery_selection import choose_plan
def worker(kind,st):
  r=subprocess.run([sys.executable,str(p/'example_job_worker.py')],input=json.dumps(dict(kind=kind,state=st)),capture_output=True,text=True,check=True,env={**os.environ,'OPENBLAS_NUM_THREADS':'1','OMP_NUM_THREADS':'1'})
  out=json.loads(r.stdout);assert 'result' in out,out
  return out['result']
def run(priority):
  preset=example_demo_presets()[priority]
  c=preset['case'];b=preset['inputs'];additions=preset['replenishments']
  fleet=b['initialFleet'];cap=b['capacity'];started=time.monotonic()
  assert b['depotStock']!=40
  s=build_initial_state(b)
  print('START',c,priority,b,flush=True)
  result=worker('initial',s);audit(s,result);assert result['allocationPolicy']=='rev32' and result['fullFront']
  recv=b['initialStock'][:];stock=b['depotStock'];history=[];stages=[];events=[];quotas=[math.ceil(d*t/100-1e-9) for d,t in zip(b['demand'],b['targets'])]
  for h in (1,2,3):
    plan=choose_plan(result['front'],priority);assert h==1 or plan['id']==result['plan']['id']
    routes=[r for r in plan['routes'] if r['round']==h and r['total']>0];qty=[0]*6
    for r in routes:
      assert 1<=r['truck']<=fleet and r['total']<=cap
      for st in r['stops']:qty[st['id']-1]+=st['qty']
    orders=[next(([x['id'] for x in r['stops']] for r in routes if r['truck']==i),[]) for i in range(1,fleet+1)]
    a=settle(dict(stock=stock,fleet=fleet,capacity=cap,demand=b['demand'],received=recv,qty=qty,orders=orders,travel=DEFAULT_TRAVEL))
    assert math.isclose(a['minutes'],max(r['minutes'] for r in routes))
    prev=recv[:];recv=[x+y for x,y in zip(recv,qty)];stock-=sum(qty)
    history.append(dict(a,round=h,planId=plan['id'],routes=routes))
    stages.append(dict(round=h,plan=plan['id'],candidateCount=len(result['front']),qty=qty,cum=recv[:],minutes=a['minutes'],stock=stock))
    for i,(before,after,q,d,quota) in enumerate(zip(prev,recv,qty,b['demand'],quotas)):
      below=[j+1 for j in range(6) if j!=i and recv[j]<quotas[j]]
      if h>1 and before>quota and q>0 and below:
        events.append(dict(round=h,shelter=i+1,before=before,after=after,added=q,quota=quota,demand=d,otherBelow=below))
    print(c,h,'candidate_count',len(result['front']),'cum',recv,'qty',qty, 'sec',round(time.monotonic()-started,1),flush=True)
    if h<3:
      add=additions[h-1]
      model,meta=build_replan_state(dict(b,throughRound=h,replenishment=add,additionalVehicles=0,received=recv,history=history,priority=priority,travel=DEFAULT_TRAVEL))
      assert meta['stockAfter']==stock+add and not meta['stopReason']
      result=worker('rolling',dict(model=model,meta=meta));assert result['completeFront'] and result['allocationPolicy']=='rev32'
      history[-1].update(replenishment=add,additionalVehicles=0);stock+=add
  e=ex_post(history,b['demand'],[t/100 for t in b['targets']],b['gamma'],stock,fleet,initial_stock=b['initialStock'],capacity=cap)
  assert events and e['shortageAndSurplus'],(c,priority,e)
  out=dict(case=c,priority=priority,inputs=b,replenishments=additions,history=history,stages=stages,events=events,summary=e,seconds=time.monotonic()-started)
  print(json.dumps(out,ensure_ascii=False),flush=True)
  print('PASS',c,priority,'events',events,'F2',e['F2ex'],'F3',e['F3ex'],flush=True)
if __name__=='__main__':
    for key in (sys.argv[1:] or ['time','urgency','balance']):run(key)
