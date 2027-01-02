"""Separate process so cancellation actually stops the MILP and frees its resources."""
import json,sys
from reference_results import lookup,audit
from small_exact import solve_exact
from example_replan import choose
from rolling_rev32 import aspiration,upper_theta,ex_post

def main():
    job=json.load(sys.stdin);kind=job['kind'];state=job['state']
    try:
        if kind=='initial':
            offer=aspiration(state['targets'],upper_theta(state),state['delta']) if 'targets' in state else None
            adopted=bool(offer and state.get('adoptAspiration',False))
            if adopted:
                state['targets']=offer['targets'];state['target']=state['targets'][0];state['delta']=offer['delta']
            r=lookup(state)
            if r is None:r=solve_exact(state,interactive=not state.get('strictRepresentative',True));audit(state,r)
            r.update(allocationPolicy=state.get('allocationPolicy','target_first'),targets=state.get('targets',[state['target']]*len(state['shelters'])),delta=state['delta'],aspirationOffer=offer,aspirationAdopted=adopted)
            r['representativeComplete']=all(p.get('representativeCertified',False) for p in r['front']) if r.get('method','').startswith('小規模') or not r.get('method','').startswith('rev32 MATLAB') else True
        else:
            s=state['model'];meta=state['meta']
            gamma=[v['gamma'] for v in s['shelters']]
            if meta['stopReason']:
                summary=ex_post(meta['history'],meta['demand'],s['targets'],gamma,meta['stockAfter'],meta['vehicleCount'],horizon=meta['maxRounds'],initial_stock=meta.get('initialStock'),capacity=meta.get('capacity',10))
                r=dict(meta=meta,allocationPolicy='target_first',stopped=True,summary=summary,targets=s['targets'])
            else:
                offer=aspiration(s['targets'],upper_theta(s),s['delta'])
                if offer and meta['adoptAspiration']:
                    s['targets']=offer['targets'];s['target']=s['targets'][0];s['delta']=offer['delta']
                r0=solve_exact(s,interactive=False);audit(s,r0)
                r=dict(meta=meta,allocationPolicy=r0['allocationPolicy'],targetQuota=r0['targetQuota'],excessConstraintVerified=True,cap=r0['cap'],p0=r0['p0'],prime=r0['prime'],recommended=r0['recommended'],plan=choose(r0['front'],meta['priority']),front=r0['front'],candidateCount=len(r0['front']),completeFront=bool(r0.get('fullFront')),representativeComplete=all(p.get('representativeCertified',False) for p in r0['front']),method=r0.get('method',''),plannedSimulation=True,targets=s['targets'],delta=s['delta'],aspirationOffer=offer,aspirationAdopted=bool(offer and meta['adoptAspiration']))
        print(json.dumps({'result':r},ensure_ascii=False,allow_nan=False))
    except (ValueError,TimeoutError) as e:print(json.dumps({'error':str(e).replace('rev32 ','').replace('Rev32 ','')},ensure_ascii=False))
if __name__=='__main__':main()
