"""Read-only MATLAB archive. Match every model input before reuse; audit each plan."""
from pathlib import Path
import json, math, copy
from functools import lru_cache
@lru_cache(maxsize=1)
def archive():
    return json.loads((Path(__file__).parent/'data/matlab_reference.json').read_text(encoding='utf-8'))
def signature(s):
    return dict(mode=s['mode'],stock=s['hubs'][0]['stock'],round=s['round'],rounds=s['rounds'],capacity=s['hubs'][0]['vehicles'][0]['capacity'],minVisit=s['minVisit'],target=s['target'],delta=s['delta'],keep=s.get('keep',True),demand=[r['demand'] for r in s['shelters']],received=[r['received'] for r in s['shelters']],gamma=[r['gamma'] for r in s['shelters']])
def audit(s,r):
    sig=signature(s);d=sig['demand'];rec=sig['received'];g=sig['gamma'];a=sig['target'];L=sig['rounds'];h=sig['round'];mn=sig['minVisit'];cap=sig['capacity'];stock=sig['stock'];K=len(d);w=1/(1-a);xy=[(0,0)]+[(q['x'],q['y']) for q in s['shelters']];active=[i for i in range(K) if d[i]-rec[i]>=mn]
    travel=s.get('travel');sigma=s.get('sigma0',5);unload=s.get('beta',.1)*s.get('boxUnits',5)
    def dist(i,j):return travel[i][j] if travel else 2*(abs(xy[i][0]-xy[j][0])+abs(xy[i][1]-xy[j][1]))
    def close(x,y):
        if abs(x-y)>1e-6:raise ValueError(f'MATLAB参照データの評価値が一致しません：{x} / {y}')
    for p in r['front']:
        cum=list(rec);times=[];f3=0;ended=False
        for j in range(L):
            seen=set();vehicles=set();span=0
            for rt in [q for q in p['routes'] if q['round']==h+j]:
                if ended or rt['truck'] in vehicles:raise ValueError('参照経路の配送回・車両制約が不正です。')
                vehicles.add(rt['truck']);ids=[q['id'] for q in rt['stops']];load=sum(q['qty'] for q in rt['stops']);nodes=[0]+ids+[0]
                if len(set(ids))!=len(ids) or seen.intersection(ids) or load>s.get('vehicleCapacities',[cap,cap])[rt['truck']-1] or load!=rt['total']:raise ValueError('参照経路の積載・訪問制約が不正です。')
                for q in rt['stops']:
                    i=q['id']-1;v=q['qty'];
                    if i not in active or int(v)!=v or v<mn:raise ValueError('参照経路の最小配送量が不正です。')
                    cum[i]+=v;seen.add(i+1)
                minutes=sigma+unload*load+sum(dist(i,k) for i,k in zip(nodes,nodes[1:]))
                close(minutes,rt['minutes']);span=max(span,minutes)
            if not vehicles:ended=True
            if j==0 and ended:raise ValueError('初回配送が空です。')
            times.append(span)
            if j<L-1:f3+=sum(g[i]*w*max(0,a-cum[i]/d[i]) for i in active)
            for i in range(K):close(cum[i]/d[i],p['coverage'][j][i])
        alloc=[x-y for x,y in zip(cum,rec)];gap=[w*(a-x/y) for x,y in zip(cum,d)];f1=max(gap[i] for i in active)+.0001*sum(gap)
        for x,y in zip(times,p['roundTimes']):close(x,y)
        base=(L-1)*sum(g[i]*w*max(0,a-cum[i]/d[i]) for i in active)
        close(base,p['base']);close(f3-base,p['delay'])
        close(sum(times),p['f2']);close(f3,p['f3']);close(f1,p['f1']);close(sum(alloc),p['total'])
        if alloc!=p['allocation'] or any(cum[i]>d[i] or (rec[i]==0 and i in active and alloc[i]<mn) for i in range(K)) or sum(alloc)>stock or f1>r['cap']+1e-7:raise ValueError('参照計画の配分制約が不正です。')
        if sig['keep'] and sum(alloc)!=r['prime']['total']:raise ValueError('参照計画の総量下限が不正です。')
    for prev,cur in zip(r['front'],r['front'][1:]):
        if not (prev['f2']<cur['f2']-1e-8 and prev['f3']>cur['f3']+1e-8):raise ValueError('非劣目的点の順序が不正です。')
    if r['recommended']!=min((p for p in r['front'] if p['f2']<=r['front'][0]['f2']+15+1e-8),key=lambda p:(p['f3'],p['f2']))['id']:raise ValueError('推奨IDが一致しません。')
    return r

def lookup(s):
    sig=signature(s)
    if s.get('sigma0',5)!=5 or s.get('beta',.1)*s.get('boxUnits',5)!=.5 or s.get('vehicleCapacities',[sig['capacity']]*2)!=[sig['capacity']]*2:
        return None
    if 'travel' in s:
        xy=[(0,0)]+[(r['x'],r['y']) for r in s['shelters']]
        normal=[[2*(abs(a[0]-b[0])+abs(a[1]-b[1])) for b in xy] for a in xy]
        if s['travel']!=normal:return None
    for entry in archive():
        if entry['config']==sig:
            r=copy.deepcopy(entry['result']);audit(s,r)
            r.update(shelters=copy.deepcopy(s['shelters']),round=s['round'],remainingRounds=s['rounds'],keep=s.get('keep',True),method='MATLAB保存済み結果（全入力一致・経路と評価値を再検算／新規最適化ではありません）')
            r['source']=str(r['source']).replace('uniform','緊急度一律').replace('urgency','避難所別緊急度')
            return r
    return None

def for_display():
    return archive()
