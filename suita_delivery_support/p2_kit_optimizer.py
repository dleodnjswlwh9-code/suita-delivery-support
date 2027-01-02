"""Auditable reference implementation of P2, complete-kit heuristic.

Rev32 F2 / F3 / visit / vehicle constraints from professor Rev32. The 100-shelter
solution is NOT claimed globally optimal (heuristic route construction).
Basic pooled integer-kit P0 is solved with the identical P1 F1 scalarization.
P0 optimality and P2 heuristic routing are reported separately. Two-hub stocks,
road closures and conditional time constraints are not certified.
Two-hub pooling and centerline/Manhattan distance are stated assumptions.
"""
from __future__ import annotations
import math
import copy
import random
from allocation_fairness import gaps, quotas, waves_ok, assignment_ok, TARGET_FIRST
from rev32_metrics import target, shortage, evaluate, epsilon_front, representative_key
from delivery_selection import choose_plan
from collections import defaultdict
from p0_kit_optimizer import optimize_p0_kits, optimize_p0prime_kits, p0_problem_signature, _optimize_p0_kits_core
from kit_planning import (clean_input,solve_p1,round_integer_p1,f1_score,
    KitInputError,TRUCK_CAP_KITS,KIT_KG,LOADING_MIN,PREP_MIN,
    UNLOADING_MIN_PER_KIT,ROAD_SPEED_KMH)

HUBS = [
 dict(id=0,name='北部輸送拠点（パナソニックスタジアム吹田）',lat=34.80275,lng=135.53815),
 dict(id=1,name='南部輸送拠点（ASKUL関西DC）',lat=34.770248,lng=135.536069),
]


def time_matrix(rows):
    coords=[(h['lat'],h['lng']) for h in HUBS]+[(r['lat'],r['lng']) for r in rows]
    mat=[]
    for lat,lng in coords:
        row=[]
        for la,lo in coords:
            km=(abs(la-lat)*111.32 + abs(lo-lng)*111.32*math.cos(math.radians((lat+la)/2)))
            row.append(km/ROAD_SPEED_KMH*60.)
        mat.append(row)
    return mat


def route_drive_breakdown(stops, hub, mat):
    """Directed road time: hub -> every shelter -> the SAME hub.

    Outbound includes all between-shelter arcs; return is the final shelter
    -> hub arc. This is used in GA, 2-opt and F2 (not merely on the map).
    """
    if not stops:
        return 0.0, 0.0
    cur = hub
    outbound = 0.0
    for shelter in stops:
        outbound += mat[cur][shelter + 2]
        cur = shelter + 2
    return outbound, mat[cur][hub]


def route_drive(stops, hub, mat):
    outbound, homeward = route_drive_breakdown(stops, hub, mat)
    return outbound + homeward


class TravelMatrix(list):
    """Travel data and handling coefficients, local to one calculation."""
    def __init__(self, values, *, loading=LOADING_MIN, prep=PREP_MIN, unloading=UNLOADING_MIN_PER_KIT):
        super().__init__(values)
        self.handling=(float(loading),float(prep),float(unloading))
        self.point_keys=None


def handling(mat):
    return getattr(mat,'handling',(LOADING_MIN,PREP_MIN,UNLOADING_MIN_PER_KIT))


def stop_start(mat,prev,i):
    keys=getattr(mat,'point_keys',None)
    return prev<2 or keys is None or keys[prev-2]!=keys[i]

def stop_count(stops,mat):
    return sum(stop_start(mat,stops[j-1]+2 if j else 0,i) for j,i in enumerate(stops))

def route_total(route,mat):
    loading,prep,unloading=handling(mat)
    return 0. if not route['stops'] else (loading + prep*stop_count(route['stops'],mat)+
        unloading*route['load']+route_drive(route['stops'],route['hub'],mat))


def insert_best(route,i,mat):
    stops=route['stops'];hub=route['hub']
    if i in stops:return 0.,stops.index(i)
    best=(math.inf,0)
    for pos in range(len(stops)+1):
        pre=(stops[pos-1]+2 if pos else hub)
        aft=(stops[pos]+2 if pos<len(stops) else hub)
        inc=mat[pre][i+2]+mat[i+2][aft]-mat[pre][aft]
        if inc<best[0]:best=(inc,pos)
    return best


def improve_2opt(route,mat):
    stops=route['stops']
    if len(stops)<4:return
    for _ in range(2):
        changed=False
        for a in range(len(stops)-2):
            for b in range(a+2,len(stops)):
                proposal=stops[:a]+list(reversed(stops[a:b+1]))+stops[b+1:]
                if route_drive(proposal,route['hub'],mat)+1e-6<route_drive(stops,route['hub'],mat):
                    stops[:]=proposal;changed=True
        if not changed:break


def improve_ga_route(route, mat):
    """Small, deterministic permutation GA for visit order, then 2-opt/Or-opt.

    Vehicle/round and delivery quantities were seeded by a separate capacity-
    feasible insertion heuristic. This does not certify a global optimum.
    """
    start=tuple(route['stops']); n=len(start)
    if n<4:return
    rng=random.Random(7919+route['truck']*173+route['round']*47+n)
    size=12; gens=14
    pop=[start]
    for _ in range(size-1):
        p=list(start);rng.shuffle(p);pop.append(tuple(p))
    def key(x):return route_drive(x,route['hub'],mat)
    for _ in range(gens):
        pop=sorted(set(pop),key=key)
        elite=pop[:max(2,min(4,len(pop)))]
        nextpop=list(elite)
        while len(nextpop)<size:
            p1,p2=rng.sample(elite,2)
            a,b=sorted(rng.sample(range(n),2))
            child=[None]*n;child[a:b]=p1[a:b]
            pool=[j for j in p2 if j not in child]
            for i in range(n):
                if child[i] is None:child[i]=pool.pop(0)
            if rng.random()<0.72:
                i,j=rng.sample(range(n),2)
                if rng.random()<0.5:child[i],child[j]=child[j],child[i]
                else:
                    item=child.pop(i);child.insert(j,item)
            nextpop.append(tuple(child))
        pop=nextpop
    best=min(pop+[start],key=key)
    if key(best)+1e-9<key(start):route['stops'][:]=best
    improve_2opt(route,mat)
    # Or-opt single-node relocation further improves noncritical paths.
    for _ in range(2):
        seq=route['stops'];base=route_drive(seq,route['hub'],mat);found=None
        for a in range(len(seq)):
            for b in range(len(seq)):
                if a==b:continue
                candidate=list(seq);item=candidate.pop(a);candidate.insert(b,item)
                t=route_drive(candidate,route['hub'],mat)
                if t+1e-7<base:
                    base=t;found=candidate
        if found is None:break
        route['stops'][:]=found


def allocate_trucks(clean, additions,mat):
    T=clean['trucks']; R=clean['rounds']; rows=clean['rows']
    # Use BOTH outward and homeward journeys for hub assignment.
    distance=[[mat[h][i+2]+mat[i+2][h] for h in range(2)] for i in range(len(rows))]
    assignment=[min(range(2),key=lambda h:distance[i][h]) for i in range(len(rows))]
    if clean['fleet'] and all('hub' in v for v in clean['fleet']):
        # The user fixed each vehicle's depot (vehicleHubCounts) and the stock of
        # each depot: honor both instead of choosing our own truck split.
        counts=[sum(v['hub']==h for v in clean['fleet']) for h in (0,1)]
        cap=[R*sum(v['capacityKits'] for v in clean['fleet'] if v['hub']==h) for h in (0,1)]
        if clean.get('hubStockKits') is not None:
            cap=[min(cap[h],clean['hubStockKits'][h]) for h in (0,1)]
        usable=[h for h in (0,1) if cap[h]>0]
        if not usable:
            raise KitInputError('拠点の車両または在庫がありません。')
        assignment=[min(usable,key=lambda h:distance[i][h]) for i in range(len(rows))]
        def load(h):return sum(additions[i] for i,a in enumerate(assignment) if a==h)
        for _ in range(len(rows)*2):
            bad=[h for h in (0,1) if load(h)>cap[h]]
            if not bad:break
            h=bad[0];other=1-h
            options=[i for i,a in enumerate(assignment) if a==h and additions[i]>0
                     and load(other)+additions[i]<=cap[other]]
            if not options:break
            i=min(options,key=lambda k:(distance[k][other]-distance[k][h])/max(1,additions[k]))
            assignment[i]=other
        if any(load(h)>cap[h] for h in (0,1)):
            # Exact whole-shelter depot split when greedy transfers fail.
            total=sum(additions); low=max(0,total-cap[1]); high=min(total,cap[0])
            if low<=high<=50000:
                states={0:(0.,0)}
                for i,q in enumerate(additions):
                    if q<=0:continue
                    cost=distance[i][0]-distance[i][1]
                    for weight,(score,mask) in list(states.items()):
                        w=weight+q
                        if w<=high and (w not in states or score+cost<states[w][0]):
                            states[w]=(score+cost,mask|(1<<i))
                feasible=[w for w in states if low<=w<=high]
                if feasible:
                    mask=states[min(feasible,key=lambda w:states[w][0])][1]
                    assignment=[0 if mask&(1<<i) else 1 for i in range(len(rows))]
            if any(load(h)>cap[h] for h in (0,1)):
                raise KitInputError('拠点別の車両容量・在庫で物資を運べません。車両台数・在庫・配送回数を確認してください。')
        return assignment,counts
    if T==1:
        best_h=min((0,1),key=lambda h:sum(additions[i]*distance[i][h] for i in range(len(rows))))
        assignment=[best_h]*len(rows)
        counts=[int(best_h==0),int(best_h==1)]
        return assignment,counts
    # Estimate necessary trips for each hub, balancing trucks without pretending
    # that the physical stock split is known (derived from the proposed plan).
    amounts=[sum(additions[i] for i,x in enumerate(assignment) if x==h) for h in range(2)]
    counts=[max(1,round(T*amounts[0]/max(1,sum(amounts)))),0]
    counts[0]=min(T-1,counts[0]);counts[1]=T-counts[0]
    # Reassign demand near boundary if one hub lacks enough round slots.
    for _ in range(len(rows)*2):
        bad=[h for h in range(2) if sum(additions[i] for i,a in enumerate(assignment) if a==h)>counts[h]*R*TRUCK_CAP_KITS]
        if not bad:break
        h=bad[0];other=1-h
        currentOther=sum(additions[i] for i,a in enumerate(assignment) if a==other)
        options=[i for i,a in enumerate(assignment) if a==h and additions[i]>0 and currentOther+additions[i]<=counts[other]*R*TRUCK_CAP_KITS]
        if not options:break
        i=min(options,key=lambda k:(distance[k][other]-distance[k][h])/max(1,additions[k]))
        assignment[i]=other
    if any(sum(additions[i] for i,a in enumerate(assignment) if a==h)>counts[h]*R*TRUCK_CAP_KITS for h in range(2)):
        raise KitInputError('拠点別の車両容量で物資を運べません。車両台数または配送回数を増やしてください。')
    return assignment,counts


def balance_round_makespan(wave,mat):
    """Local F2 makespan improvement without changing quantities or F3."""
    loading,prep,unloading=handling(mat)
    if sum(bool(r['stops']) for r in wave)<2:return
    for _ in range(32):
        durations=[route_total(rt,mat) for rt in wave]
        baseline=max(durations)
        critical=[rt for rt,time in zip(wave,durations) if time>=baseline-0.01]
        best=None;best_value=baseline
        for origin in critical:
            for target in wave:
                if target is origin or target['hub']!=origin['hub']:continue
                # One shelter changes trucks within the SAME delivery round.
                for i in origin['stops']:
                    qi=origin['quantities'][i]
                    if i not in target['quantities'] and target['load']+qi<=target['capacityKits']:
                        oo=[q for q in origin['stops'] if q!=i]
                        tt=target['stops']+[i]
                        t1=(loading+prep*stop_count(oo,mat)+unloading*(origin['load']-qi)+route_drive(oo,origin['hub'],mat)) if oo else 0
                        t2=loading+prep*stop_count(tt,mat)+unloading*(target['load']+qi)+route_drive(tt,target['hub'],mat)
                        val=max(t1,t2,max((d for rt,d in zip(wave,durations) if rt is not origin and rt is not target),default=0))
                        if val+0.05<best_value:
                            best=('move',origin,target,i,None);best_value=val
                    # Capacity-compatible swap of two shelter deliveries.
                    for j in target['stops']:
                        qj=target['quantities'][j]
                        if i in target['quantities'] or j in origin['quantities']:continue
                        if origin['load']-qi+qj>origin['capacityKits'] or target['load']-qj+qi>target['capacityKits']:continue
                        oo=[j if v==i else v for v in origin['stops']]
                        tt=[i if v==j else v for v in target['stops']]
                        t1=loading+prep*stop_count(oo,mat)+unloading*(origin['load']-qi+qj)+route_drive(oo,origin['hub'],mat)
                        t2=loading+prep*stop_count(tt,mat)+unloading*(target['load']-qj+qi)+route_drive(tt,target['hub'],mat)
                        val=max(t1,t2,max((d for rt,d in zip(wave,durations) if rt is not origin and rt is not target),default=0))
                        if val+0.05<best_value:
                            best=('swap',origin,target,i,j);best_value=val
        if best is None:break
        typ,origin,target,i,j=best
        qi=origin['quantities'].pop(i);origin['stops'].remove(i);origin['load']-=qi
        if typ=='move':
            target['stops'].append(i);target['quantities'][i]=qi;target['load']+=qi
        else:
            qj=target['quantities'].pop(j);target['stops'].remove(j);target['load']-=qj
            origin['stops'].append(j);origin['quantities'][j]=qj;origin['load']+=qj
            target['stops'].append(i);target['quantities'][i]=qi;target['load']+=qi
        improve_2opt(origin,mat);improve_2opt(target,mat)



def absorb_subminimum_remainder(i,left,routes,hubs,delta,mat):
    """Prevent illegal 1..delta-1 deliveries produced by greedy chunk packing.

    First expand an existing visit. If no space, relocate a small previous visit,
    or shift delta kits from a larger previous visit to another round.
    """
    old=[]
    for wave in routes:
        for rt in wave:
            if i in rt['quantities']:
                old.append(rt)
    for rt in old:
        if rt['load']+left<=rt['capacityKits']:
            rt['quantities'][i]+=left;rt['load']+=left
            return True
    for origin in sorted(old,key=lambda r:r['quantities'][i]):
        q=origin['quantities'][i]
        shift=delta if q>=2*delta else q
        target_qty=left+shift
        candidates=[]
        for wave in routes:
            for dest in wave:
                if (dest is origin or dest['hub']!=hubs[i] or dest['load']+target_qty>dest['capacityKits']
                    or (dest['round']==origin['round'] and q>shift)):
                    continue
                # One vehicle per shelter per round, except when the original
                # visit will disappear after relocation.
                collision=any(i in r['quantities'] for r in wave if r is not origin)
                if collision:continue
                inc,pos=insert_best(dest,i,mat)
                candidates.append((dest['round'],inc,dest['truck'],dest,pos))
        if not candidates:continue
        _,_,_,dest,pos=min(candidates,key=lambda q:q[:3])
        if q==shift:
            origin['stops'].remove(i);del origin['quantities'][i];origin['load']-=q
        else:
            origin['quantities'][i]-=shift;origin['load']-=shift
        dest['stops'].insert(pos,i);dest['quantities'][i]=target_qty;dest['load']+=target_qty
        return True
    return False

def build_route_plan(clean, additions, mat=None, *, policy="default"):
    n=len(clean['rows']);T=clean['trucks'];R=clean['rounds'];mat=mat if mat is not None else time_matrix(clean['rows'])
    loading,prep,unloading=handling(mat)
    hubs,counts=allocate_trucks(clean,additions,mat)
    if all('hub' in v for v in clean['fleet']):
        truck_hubs=[v['hub'] for v in clean['fleet']]
    else:
        truck_hubs=[h for h in range(2) for _ in range(counts[h])]
    routes=[[dict(round=r+1,truck=t+1,hub=truck_hubs[t],stops=[],quantities={},load=0,
                  capacityKits=clean['fleet'][t]['capacityKits'],vehicleType=clean['fleet'][t]['type'])
             for t in range(T)] for r in range(R)]
    assigned=[0]*n
    # The first delivery to every shelter is mandatory unless it has been visited.
    mandatory=[i for i,row in enumerate(clean['rows']) if additions[i]>0 and not row['visited']]
    mandatory.sort(key=lambda i:(-min(mat[0][i+2]+mat[i+2][0],mat[1][i+2]+mat[i+2][1]),-additions[i]))
    if policy=='early':
        mandatory.sort(key=lambda i:(-clean['rows'][i]['urgency']*shortage(clean['rows'][i],0,clean['a']),-additions[i],i))
    elif policy=='near':
        mandatory.sort(key=lambda i:(min(mat[0][i+2]+mat[i+2][0],mat[1][i+2]+mat[i+2][1]),-additions[i],i))
    for i in mandatory:
        cand=[]
        for r in range(R):
            for t in range(T):
                route=routes[r][t]
                if route['hub']!=hubs[i] or route['load']+clean['delta']>route['capacityKits']:continue
                inc,pos=insert_best(route,i,mat)
                # Travel impact, minus a small bias toward earlier rounds (F3).
                est=max(route_total(q,mat) for q in routes[r])
                obj=max(est,route_total(route,mat)+inc+prep+(loading if not route['stops'] else 0))+r*1000
                cand.append((obj,r,t,pos))
        if not cand:
            raise KitInputError('フィードバック制約により必須訪問の経路を作れません。')
        _,r,t,pos=min(cand)
        route=routes[r][t]
        route['stops'].insert(pos,i);route['quantities'][i]=clean['delta']
        route['load']+=clean['delta'];assigned[i]+=clean['delta']
    # Remaining kit volume: earliest round first with suitable truck capacity.
    todo=sorted(range(n),key=lambda i: (additions[i], clean['a']-(clean['rows'][i]['stock']+assigned[i])/max(1,clean['rows'][i]['demand'])),reverse=True)
    if policy=='early':
        todo.sort(key=lambda i:(-clean['rows'][i]['urgency']*shortage(clean['rows'][i],assigned[i],clean['a']),-additions[i],i))
    elif policy=='near':
        todo.sort(key=lambda i:(min(mat[0][i+2]+mat[i+2][0],mat[1][i+2]+mat[i+2][1]),-additions[i],i))
    for i in todo:
        left=additions[i]-assigned[i]
        while left>0:
            if left<clean['delta']:
                if absorb_subminimum_remainder(i,left,routes,hubs,clean['delta'],mat):
                    assigned[i]+=left
                    left=0
                    break
                raise KitInputError('最小配送単位に満たない残量を既存配送にまとめられません。')
            choices=[]
            for r in range(R):
                occupied=any(i in rt['quantities'] for rt in routes[r])
                for t in range(T):
                    route=routes[r][t]
                    if route['hub']!=hubs[i] or route['load']>=route['capacityKits']:continue
                    if occupied and i not in route['quantities']:continue
                    if i not in route['quantities'] and (left<clean['delta'] or route['capacityKits']-route['load']<clean['delta']):continue
                    inc,pos=insert_best(route,i,mat)
                    choices.append((r,0 if i in route['quantities'] else inc,t,pos))
            if not choices:
                # A shelter may only be served by one truck per round. Free
                # capacity on another truck by relocating one of the OTHER
                # stops from the shelter's current route within that round.
                repaired=False
                for rr,wave in enumerate(routes):
                    if repaired:break
                    for origin in wave:
                        if i not in origin['quantities']:continue
                        for j in sorted((q for q in origin['stops'] if q!=i),key=lambda q:origin['quantities'][q]):
                            qty=origin['quantities'][j]
                            candidates=[dest for dest in wave if dest is not origin and dest['hub']==origin['hub']
                                        and j not in dest['quantities'] and dest['load']+qty<=dest['capacityKits']]
                            if not candidates:continue
                            dest=min(candidates,key=lambda q:insert_best(q,j,mat)[0]);_,pos=insert_best(dest,j,mat)
                            dest['stops'].insert(pos,j);dest['quantities'][j]=qty;dest['load']+=qty
                            origin['stops'].remove(j);origin['load']-=qty;del origin['quantities'][j]
                            repaired=True;break
                        if repaired:break
                if repaired:continue
                raise KitInputError('指定回数では一部避難所への配送量を割り当てられません。配送回数・車両台数を確認してください。')
            r,inc,t,pos=min(choices);route=routes[r][t]
            amount=min(left,route['capacityKits']-route['load'])
            if i not in route['quantities']:
                if amount<clean['delta']:raise KitInputError('配送単位を満たせません。')
                route['stops'].insert(pos,i);route['quantities'][i]=0
            route['quantities'][i]+=amount;route['load']+=amount;left-=amount;assigned[i]+=amount
    for wave in routes:
        for route in wave: improve_ga_route(route,mat)
        balance_round_makespan(wave,mat)
    return routes,mat,counts,assigned


def _fallback_whole_visit_milp(clean, additions, mat=None):
    """Small/medium exact capacity assignment fallback when greedy packing fails.

    This MILP proves *packing feasibility*, not optimal P2 routes or P0. Each
    positive shelter is delivered in one visit, so splitting is not attempted.
    Return None if inapplicable or if MILP cannot establish feasibility within
    its time budget; never label a timeout as a mathematical impossibility.
    """
    from scipy.optimize import milp, Bounds, LinearConstraint
    from scipy.sparse import lil_matrix
    positive=[i for i,q in enumerate(additions) if q>0]
    T=clean['trucks'];R=clean['rounds'];n=len(positive)
    if not positive:return None
    capacities=[v['capacityKits'] for v in clean['fleet']]
    if (n>45 or T*R>100 or n*T*R>2800 or
        any(additions[i]>max(capacities) or additions[i]<clean['delta'] for i in positive)):
        return None
    if sum(additions)>R*sum(capacities):return None
    mat=mat if mat is not None else time_matrix(clean['rows'])
    # Capacity-repair hub costs must also contain the return trip.
    dist=[[mat[h][i+2]+mat[i+2][h] for h in range(2)] for i in positive]
    expected=sum(additions[i]*(dist[k][0]<=dist[k][1]) for k,i in enumerate(positive))
    best_north=round(T*expected/max(1,sum(additions)))
    if T==1: candidates=[0,1]
    else: candidates=sorted(range(T+1), key=lambda v:(abs(v-best_north), v))
    slots=T*R
    # Each item is placed in one truck/round slot; each slot has a capacity.
    # The hub of a truck is constant across its successive rounds.
    A=lil_matrix((n+slots,n*slots),dtype=float)
    for ii,i in enumerate(positive):
        for j in range(slots):
            z=ii*slots+j
            A[ii,z]=1
            A[n+j,z]=additions[i]
    A=A.tocsc()
    lb=[1.]*n+[0.]*slots
    ub=[1.]*n+[float(capacities[j%T]) for j in range(slots)]
    constraints=LinearConstraint(A,lb,ub)
    rng=Bounds(0,1)
    fixed_hubs=([v['hub'] for v in clean['fleet']]
                if all('hub' in v for v in clean['fleet']) else None)
    if fixed_hubs is not None:candidates=[sum(h==0 for h in fixed_hubs)]
    for north in candidates:
        truck_hubs=fixed_hubs if fixed_hubs is not None else [0]*north+[1]*(T-north)
        costs=[]
        for ii,i in enumerate(positive):
            for r in range(R):
                for t in range(T):
                    h=truck_hubs[t]
                    # Dispatch earlier (F3) and reduce travel-distance proxy.
                    costs.append(r*1000+dist[ii][h]*.1+(t+.01)*.00001)
        ans=milp(costs, integrality=[1]*(n*slots),bounds=rng,
                 constraints=constraints,options={'mip_rel_gap':0.0})
        if ans.x is None or any(abs(sum(ans.x[ii*slots+j] for j in range(slots))-1)>1e-3 for ii in range(n)):
            continue
        routes=[[dict(round=r+1,truck=t+1,hub=truck_hubs[t],stops=[],quantities={},load=0,
                      capacityKits=clean['fleet'][t]['capacityKits'],vehicleType=clean['fleet'][t]['type'])
                 for t in range(T)] for r in range(R)]
        for ii,i in enumerate(positive):
            j=max(range(slots),key=lambda v:ans.x[ii*slots+v]);r,t=divmod(j,T)
            rt=routes[r][t];q=additions[i]
            _,pos=insert_best(rt,i,mat)
            rt['stops'].insert(pos,i);rt['quantities'][i]=q;rt['load']+=q
        if any(rt['load']>rt['capacityKits'] for wave in routes for rt in wave):continue
        for wave in routes:
            for rt in wave:improve_ga_route(rt,mat)
            balance_round_makespan(wave,mat)
        assigned=list(additions)
        validate_plan(clean,routes,assigned)
        return routes,mat,[north,T-north],assigned
    return None


def validate_plan(clean, routes, assigned):
    rows=clean['rows'];R=clean['rounds'];T=clean['trucks'];d=clean['delta']
    if len(assigned)!=len(rows) or any(q<0 or q!=int(q) for q in assigned):raise KitInputError('配送量が不正です。')
    if any(assigned[i]>r['remaining'] for i,r in enumerate(rows)):raise KitInputError('需要量を超える配送です。')
    if sum(assigned)>clean['available']:raise KitInputError('拠点在庫を超える配送です。')
    if len(routes)!=R or any(len(wave)!=T for wave in routes):raise KitInputError('車両・回数の割当が不正です。')
    if not any(rt['load'] for rt in routes[0]):raise KitInputError('現在回の使用が必須です。')
    for wave in routes:
        seen=set()
        for route in wave:
            if clean.get('vehicleHubCounts') is not None and route['hub']!=clean['fleet'][route['truck']-1]['hub']:
                raise KitInputError('車両が指定拠点以外から出発しています。')
            if route['load']>clean['fleet'][route['truck']-1]['capacityKits'] or route['load']!=sum(route['quantities'].values()):raise KitInputError('車両容量を超えています。')
            if len(route['stops'])!=len(route['quantities']) or set(route['stops'])!=set(route['quantities']):raise KitInputError('経路の接続が不正です。')
            for i,q in route['quantities'].items():
                if i in seen or q<d or q!=int(q):raise KitInputError('重複訪問・最小配送量に違反しています。')
                seen.add(i)
    if not waves_ok(rows,[{i:q for rt in wave for i,q in rt["quantities"].items()} for wave in routes]):
        raise KitInputError("目標未達の避難所が残る回に、目標を超える追加配送があります。")
    counted=[0]*len(rows)
    for wave in routes:
        for rt in wave:
            for i,q in rt['quantities'].items():counted[i]+=q
    if counted!=list(assigned):raise KitInputError('施設別配送量と車両経路の数量が一致しません。')
    if clean.get('hubStockKits') is not None:
        for h in (0,1):
            total=sum(rt['load'] for wave in routes for rt in wave if rt['hub']==h)
            if total>clean['hubStockKits'][h]:raise KitInputError(f'{h+1}番拠点の在庫不足：{total} > {clean["hubStockKits"][h]}キット')
    if any(not r['visited'] and r['remaining']>=d and assigned[i]<d for i,r in enumerate(rows)):
        raise KitInputError('必須訪問が満たされていません。')
    if [sum(1 for rt in wave if rt['load'])>0 for wave in routes].count(False) and any(
        any(rt['load'] for rt in routes[r+1]) and not any(rt['load'] for rt in routes[r]) for r in range(R-1)):
        raise KitInputError('配送回の連続使用制約が満たされていません。')


def build_p0_seed_routes(clean, p0, mat):
    """Construct actual hub-return routes from a certified/feasible reduced-P0
    *vehicle-round-quantity* assignment. This preserves F1 and every visit,
    but depot availability/closure/time constraints remain unverified.
    """
    n=len(clean['rows']);T=clean['trucks'];R=clean['rounds']
    by_truck=[[] for _ in range(T)]
    for assignment in p0['assignment']:
        by_truck[assignment['truck']-1].extend(v['index'] for v in assignment['visits'])
    # In expanded mode the physical hub is fixed in P0 and P2 alike.
    truck_hubs=[]
    for t,stops in enumerate(by_truck):
        hub=(clean['fleet'][t]['hub'] if 'hub' in clean['fleet'][t] else
             min((0,1),key=lambda h:sum(mat[h][i+2]+mat[i+2][h] for i in stops)))
        truck_hubs.append(hub)
    routes=[[dict(round=r+1,truck=t+1,hub=truck_hubs[t],stops=[],quantities={},load=0,
                  capacityKits=clean['fleet'][t]['capacityKits'],vehicleType=clean['fleet'][t]['type'])
             for t in range(T)] for r in range(R)]
    additions=[0]*n
    for assignment in p0['assignment']:
        rt=routes[assignment['round']-1][assignment['truck']-1]
        for visit in assignment['visits']:
            i=visit['index'];q=int(visit['kits'])
            _,pos=insert_best(rt,i,mat)
            rt['stops'].insert(pos,i);rt['quantities'][i]=q;rt['load']+=q
            additions[i]+=q
    for wave in routes:
        for rt in wave:improve_2opt(rt,mat)
        balance_round_makespan(wave,mat)
    validate_plan(clean,routes,additions)
    return routes,mat,[truck_hubs.count(0),truck_hubs.count(1)],additions


def schedule_and_check(clean, routes, mat):
    """Actual route order with shared loading waves and per-shelter time windows.

    Time windows use minutes since the beginning of the plan (all rounds);
    a vehicle may wait for a shelter to open. The final return counts in F2.
    This is an exact validation of THIS candidate route, not a MILP proof.
    """
    loading,prep,unloading=handling(mat)
    elapsed=0.;scheduled=[];round_times=[]
    for wave in routes:
        active=[rt for rt in wave if rt['stops']]
        waves=max((math.ceil(sum(rt['hub']==h for rt in active)/clean['loadingParallel'][h]) for h in (0,1)),default=0)
        load_min=loading*waves if active else 0.
        durations=[];wave_scheduled={}
        for rt in active:
            clock=elapsed+load_min;cur=rt['hub'];times=[]
            for i in rt['stops']:
                clock+=mat[cur][i+2]
                name=clean['rows'][i]['name'];win=clean['visitWindows'].get(name)
                if win:
                    clock=max(clock,float(win[0]))
                    if clock>win[1]+1e-6:
                        raise KitInputError(f'訪問時間帯に到着できません：{name}（第{rt["round"]}回）')
                arrival=clock;clock+=prep*stop_start(mat,cur,i)+unloading*rt['quantities'][i]
                if win and clock>win[1]+1e-6:
                    raise KitInputError(f'訪問時間帯内に荷卸しが完了しません：{name}')
                times.append((i,arrival))
                cur=i+2
            clock+=mat[cur][rt['hub']]
            durations.append(clock-elapsed)
            wave_scheduled[rt['truck']]=(times,clock-elapsed,load_min)
        span=max(durations,default=0.)
        if clean['maxRoundMinutes'] is not None and span>clean['maxRoundMinutes']+1e-5:
            raise KitInputError(f'第{len(round_times)+1}回の所要時間{span:.1f}分が上限{clean["maxRoundMinutes"]}分を超過')
        round_times.append(span);scheduled.append(wave_scheduled);elapsed+=span
    if clean['maxTotalMinutes'] is not None and elapsed>clean['maxTotalMinutes']+1e-5:
        raise KitInputError(f'累積所要時間{elapsed:.1f}分が上限{clean["maxTotalMinutes"]}分を超過')
    return round_times,scheduled


def candidate_f3(clean, routes):
    """Rev32 F3 = sum of per-round MAX weighted shortfalls + R * terminal SUM.

    The target rate, shelter urgency and visit status affect intermediate maxima.
    The terminal unweighted shortage uses w, not urgency gamma (MATLAB plan_metrics).
    Empty final rounds remain in the fixed planning horizon R.
    """
    rounds=[]
    for wave in routes:
        q=[0]*len(clean['rows'])
        for rt in wave:
            for i,v in rt['quantities'].items():q[i]+=v
        rounds.append(q)
    return evaluate(clean['rows'],rounds,[],0,0,clean['a'],clean['delta'])['f3']


def diversified_p0_route_candidates(clean, seed):
    """Feasible-candidate search beyond the single mixed-fleet P0 route.

    Keep the EXACT per-facility integer quantity and vehicle hub. Explore
    alternate visit orders and distribute different shelters across rounds of
    the SAME vehicle. Routes are only accepted after the full scheduler and
    F1/capacity/inventory checks; no claim of a global F2 optimum.
    """
    base,mat,counts,additions=seed
    # Intra-route genetic+2opt improvement (retains visit round and stock).
    ga=copy.deepcopy(base)
    for wave in ga:
        for rt in wave: improve_ga_route(rt,mat)
        balance_round_makespan(wave,mat)
    yield 'P0-MILP-incumbent-GA-and-2opt', (ga,mat,counts,additions)

    if clean['rounds']<2:
        return
    # Planned split policies: change only the round of a shelter assigned to
    # the SAME truck, leaving quantities, hub and vehicle capacity unchanged.
    # They are alternative candidate starts, not a promise of completion time
    # reduction; F3 explicitly penalizes delayed supply.
    for ratio,label in ((.35,'35'),(.55,'55')):
        waves=copy.deepcopy(ga)
        moved=0
        # Split the first occupied round into two consecutive waves.
        for rt in waves[0]:
            if len(rt['stops'])<2:continue
            target=waves[1][rt['truck']-1]
            if target['hub']!=rt['hub'] or target['stops']:continue
            size=min(len(rt['stops'])-1,max(1,round(len(rt['stops'])*ratio)))
            # Alternate stops instead of naively removing the farthest: this
            # starts two compact routes after 2-opt improves their orders.
            selected=rt['stops'][::2][:size]
            for i in selected:
                q=rt['quantities'].pop(i)
                rt['stops'].remove(i);rt['load']-=q
                target['stops'].append(i);target['quantities'][i]=q;target['load']+=q
                moved+=1
        if not moved:continue
        for wave in waves[:2]:
            for rt in wave:improve_ga_route(rt,mat)
            balance_round_makespan(wave,mat)
        yield 'P0-MILP-round-split-'+label+'pct', (waves,mat,counts,additions)


def _checked_route_candidate(clean, method, route_bundle):
    routes,mat,counts,actual=route_bundle
    validate_plan(clean,routes,actual)
    round_times,scheduled=schedule_and_check(clean,routes,mat)
    events=[];rounds=[];travel=0.;route_key=[]
    for r,wave in enumerate(routes):
        qty=[0]*len(clean['rows'])
        for rt in wave:
            K=len(clean['rows']); ids=[i+1 for i in rt['stops']]
            route_key.extend(ids+[0]*(K-len(ids)) if ids else [K+1]+[0]*(K-1))
            if not rt['stops']:continue
            travel+=route_drive(rt['stops'],rt['hub'],mat)
            _,prep,unloading=handling(mat)
            prev=rt['hub']
            for i,arr in scheduled[r][rt['truck']][0]:
                q=rt['quantities'][i];qty[i]+=q;events.append((arr+prep*stop_start(mat,prev,i)+unloading*q,i,q));prev=i+2
        rounds.append(qty)
    metrics=evaluate(clean['rows'],rounds,events,sum(round_times),travel,clean['a'],clean['delta'],clean.get('currentRound',1),route_key)
    # Paper (44): F2 = sum_r H_r (rounds run one after another, so the
    # operation finishes after the SUM of the round makespans).
    return dict(method=method,bundle=route_bundle,
        f1=float(f1_score(clean['rows'],actual,clean['a'],clean['rho'],clean['delta'])),
        f2=float(sum(round_times)),totalMinutes=float(sum(round_times)),
        maxRoundMinutes=float(max(round_times,default=0.)),
        **metrics)


def _valid_reused_p0(data,clean,p1,prior):
    """Server-side reuse ONLY when the entire P0 snapshot still matches.

    This accepts a server-owned cached result, not an arbitrary browser result.
    Validate the complete integer visit assignment and conservative route
    before bypassing the P0 MILP; stale/incorrect cache values are discarded.
    """
    if not isinstance(prior,dict) or not prior.get('feasible') or not prior.get('assignment'):
        return False
    if prior.get('p0InputSignature')!=p0_problem_signature(data,clean=clean):
        return False
    if abs(float(prior.get('f1Star',float('inf')))-p1['f1'])>1e-6:
        return False
    try:
        trial=build_p0_seed_routes(clean,prior,time_matrix(clean['rows']))
        routes,mat,_,additions=trial
        if any(not isinstance(x,int) or x<0 for x in additions):return False
        if additions!=prior['plannedAdditions']:return False
        f1=f1_score(clean['rows'],additions,clean['a'],clean['rho'],clean['delta'])
        if abs(f1-float(prior['f1Feasible']))>1e-6:return False
        if abs(max(0.,f1-p1['f1'])-float(prior['etaUpperBound']))>1e-6:return False
        return True
    except (KitInputError,IndexError,KeyError,TypeError,ValueError,OverflowError):
        return False


def optimize_p2_kit(data, driving_matrix=None, matrix_source=None, matrix_note=None, p0_result=None, *, clean=None):
    if (data or {}).get('roadMode', 'all') != 'all':
        raise KitInputError('緊急交通路優先は現在未実装です。すべての道路を利用してください。')
    c=clean if clean is not None else clean_input(data);p1=solve_p1(c)
    # P0 is always evaluated on original facility records. P2 may use a
    # centroid as its travel stop without collapsing any facility's demand.
    route_clean=copy.deepcopy(c)
    route_clean['currentRound']=int((data or {}).get('currentRound',1))
    delivery_points=(data or {}).get('deliveryPoints')
    if delivery_points is not None:
        if not isinstance(delivery_points,list) or len(delivery_points)!=len(c['rows']):
            raise KitInputError('代表点の施設対応が一致しません。配送条件を再保存してください。')
        for i,dp in enumerate(delivery_points):
            if not isinstance(dp,dict) or not str(dp.get('name') or '').strip():
                raise KitInputError('配送代表点の名称が不正です。')
            try:lat=float(dp['lat']);lng=float(dp['lng'])
            except (KeyError,TypeError,ValueError,OverflowError):
                raise KitInputError('配送代表点の位置が不正です。')
            if not math.isfinite(lat) or not math.isfinite(lng) or not (33<lat<36 and 134<lng<138):
                raise KitInputError('配送代表点の位置が大阪周辺の有効座標ではありません。')
            route_clean['rows'][i].update(lat=lat,lng=lng,deliveryPointName=str(dp['name']))
    if driving_matrix is not None:
        n=len(c['rows'])+2
        if len(driving_matrix)!=n or any(len(row)!=n for row in driving_matrix):
            raise KitInputError('Google道路時間行列のサイズが不正です。')
        if any(not math.isfinite(float(t)) or float(t)<0 for row in driving_matrix for t in row):
            raise KitInputError('Google道路時間行列に無効な値があります。')
    # P1 delivers its ideal objective value; the delivery stage must use an
    # identical input snapshot, not silently recompute a different P1 case.
    reference=(data or {}).get('p1ReferenceF1')
    if reference is not None:
        try:reference=float(reference)
        except (TypeError,ValueError,OverflowError):
            raise KitInputError('P1の評価値が不正です。配分計画を再計算してください。')
        if not math.isfinite(reference) or abs(reference-p1['f1'])>max(1e-5,1e-7*abs(p1['f1'])):
            raise KitInputError('P1とP2の入力条件が一致しません。希求水準・在庫・避難者数・配送条件を確認して配分計画から再計算してください。')
    # The basic P0 MILP is solved on the EXACT SAME grouped (or ungrouped)
    # shelter snapshot as this P2. A feasible P0 incumbent is an operational
    # evaluation bound, but not a global optimum unless certified.
    p0_reused=_valid_reused_p0(data,c,p1,p0_result)
    p0=p0_result if p0_reused else optimize_p0_kits(data,clean=c,p1=p1)
    if not p0.get('feasible'):
        raise KitInputError('P0で実行可能な配分案を得られませんでした。条件を確認してP0から再計算してください。')
    raw_mat=driving_matrix if driving_matrix is not None else time_matrix(route_clean['rows'])
    stop_work=float(c.get('stopWorkMinutes',5))
    loading,_,unloading=handling(raw_mat)
    mat=TravelMatrix(raw_mat,loading=loading,prep=stop_work,unloading=unloading)
    if delivery_points is not None:mat.point_keys=[(r['deliveryPointName'],r['lat'],r['lng']) for r in route_clean['rows']]
    loading,prep,unloading=handling(mat)
    delta_f1=float((data or {}).get('p2DeltaF1',0) or 0)
    if not math.isfinite(delta_f1) or not 0<=delta_f1<=10:
        raise KitInputError('P2の許容幅Δは0～10の数値で入力してください。')
    # rev27 P0′: same fairness cap as P2, maximise shippable integer kits.
    # This stage is a reduced allocation/dispatch MILP, not the full road MILP.
    p0prime=optimize_p0prime_kits(data,clean=c,p1=p1,p0=p0,delta_f1=delta_f1)
    # A conservative reduced MILP incumbent is not an upper bound on actual routes.
    all_stock=(data or {}).get('requireAllStock') is True
    if all_stock and p0prime.get('maxCertifiedReduced') and p0prime['totalKits']<c['available']:
        raise KitInputError('全量配送と目標達成優先・既存制約が両立しません。総量下限は実行可能最大量を使用してください。')
    required_total=c['available'] if all_stock else int(p0prime['totalKits'])
    candidates=[];candidate_errors=[]
    try:
        if any(v['type']=='4t' for v in c['fleet']):
            raise KitInputError('混合車種はP0のMILP割当を用います。')
        xs=round_integer_p1(c,p1)
        try:
            cand=build_route_plan(route_clean,xs,mat)
            method='greedy-with-local-improvement'
        except KitInputError as primary_error:
            recovered=_fallback_whole_visit_milp(route_clean,xs,mat)
            if recovered is None:raise primary_error
            cand=recovered;method='MILP-capacity-repair'
        candidates.append(_checked_route_candidate(route_clean,method,cand))
    except KitInputError as error:candidate_errors.append(str(error))
    try:
        seed=build_p0_seed_routes(route_clean,p0,mat)
        candidates.append(_checked_route_candidate(route_clean,'P0-MILP-incumbent-route-seed',seed))
        for method,variant in diversified_p0_route_candidates(route_clean,seed):
            try:candidates.append(_checked_route_candidate(route_clean,method,variant))
            except KitInputError as error:candidate_errors.append(method+': '+str(error)[:100])
    except KitInputError as error:candidate_errors.append(str(error))
    if not p0prime.get('fromP0'):
        try:
            prime_routes=build_p0_seed_routes(route_clean,p0prime,mat)
            candidates.append(_checked_route_candidate(route_clean,'P0′-max-total-route-seed',prime_routes))
            for method,variant in diversified_p0_route_candidates(route_clean,prime_routes):
                try:candidates.append(_checked_route_candidate(route_clean,'P0′-'+method,variant))
                except KitInputError as error:candidate_errors.append(method+': '+str(error)[:100])
        except KitInputError as error:candidate_errors.append('P0′配送経路:'+str(error))
    # Reuse the SAME dispatch MILP for a compact candidate. The P0 optimum
    # is indifferent to the number of rounds; a shortest-horizon feasible
    # seed can materially improve P2. Validate on the ORIGINAL horizon so F3
    # still includes shortage at every non-final round. Bounded extra work
    # for both city and example inputs, never a separate solver.
    floor_rounds=max(1,math.ceil(required_total/sum(v['capacityKits'] for v in c['fleet'])))
    if floor_rounds<c['rounds'] and len(c['rows'])*c['trucks']*floor_rounds<=2800:
        try:
            short=dict(c,rounds=floor_rounds)
            compact=_optimize_p0_kits_core(data,clean=short,p1=solve_p1(short),
                objective_mode='max_total',fairness_cap=float(p0['f1Feasible'])+delta_f1,
                minimum_total=required_total)
            if compact.get('feasible') and sum(compact['plannedAdditions'])>=required_total:
                bundle=build_p0_seed_routes(route_clean,compact,mat)
                candidates.append(_checked_route_candidate(route_clean,'compact-dispatch-MILP',bundle))
                for method,variant in diversified_p0_route_candidates(route_clean,bundle):
                    try:candidates.append(_checked_route_candidate(route_clean,'compact-'+method,variant))
                    except KitInputError as error:candidate_errors.append(str(error)[:100])
        except KitInputError as error:candidate_errors.append('compact-dispatch: '+str(error)[:100])
    # A hub-star upper-bound time model can reject a perfectly usable tour.
    # If the strict full-stock search still has no candidate, use a bounded
    # assignment-only MILP with EXACT stock and F1 as a proposal generator.
    # Actual time windows and every time limit are rechecked on the original
    # route_clean before the candidate is accepted. No user condition changes.
    if not any(opt['f1']<=float(p0['f1Feasible'])+delta_f1+1e-5
                             and sum(opt['bundle'][3])>=required_total for opt in candidates):
        min_horizon=floor_rounds
        if c.get('hubStockKits') is not None and all('hub' in v for v in c['fleet']):
            for h in (0,1):
                capacity=sum(v['capacityKits'] for v in c['fleet'] if v['hub']==h)
                if capacity:min_horizon=max(min_horizon,math.ceil(c['hubStockKits'][h]/capacity))
        for horizon in sorted(set((min_horizon,min(c['rounds'],min_horizon+1),c['rounds']))):
            if horizon<1 or horizon>c['rounds'] or len(c['rows'])*c['trucks']*horizon>15000:continue
            try:
                proposal=dict(route_clean,rounds=horizon,maxRoundMinutes=None,maxTotalMinutes=None)
                exact=_optimize_p0_kits_core(data,clean=proposal,p1=solve_p1(proposal),
                    objective_mode='max_total',fairness_cap=float(p0['f1Feasible'])+delta_f1,
                    minimum_total=required_total)
                if not exact.get('feasible') or sum(exact['plannedAdditions'])<required_total:continue
                bundle=build_p0_seed_routes(route_clean,exact,mat)
                candidates.append(_checked_route_candidate(route_clean,'full-stock-assignment-route-verified',bundle))
                for method,variant in diversified_p0_route_candidates(route_clean,bundle):
                    try:candidates.append(_checked_route_candidate(route_clean,'full-stock-'+method,variant))
                    except KitInputError as error:candidate_errors.append(str(error)[:100])
                break
            except KitInputError as error:candidate_errors.append('全量配送再探索: '+str(error)[:100])
    # Reordering complete active waves is a shared F3 candidate operation;
    # quantities and vehicle assignment stay fixed. Revalidate windows/time.
    if c['rounds']>1:
        for opt in list(candidates):
            routes,mt,counts,actual=opt['bundle'];active=[w for w in routes if any(rt['load'] for rt in w)]
            if len(active)<2:continue
            def early_score(w):
                return sum(c['rows'][i]['urgency']*min(q,max(0,target(c['rows'][i],c['a'])*c['rows'][i]['demand']-c['rows'][i]['stock']))/max(1,c['rows'][i]['demand']) for rt in w for i,q in rt['quantities'].items())
            ordered=sorted(active,key=early_score,reverse=True)+[w for w in routes if not any(rt['load'] for rt in w)]
            if ordered==routes:continue
            alt=copy.deepcopy(ordered)
            for j,w in enumerate(alt):
                for rt in w:rt['round']=j+1
            try:candidates.append(_checked_route_candidate(route_clean,opt['method']+'-early-supply',(alt,mt,counts,actual)))
            except KitInputError as error:candidate_errors.append(str(error)[:100])
    allowed=float(p0['f1Feasible'])+delta_f1+1e-5
    # Rev32 compares routes at one fixed maximum shipment total, not at varying volume.
    if not all_stock and not p0prime.get('maxCertifiedReduced'):
        verified=max((sum(q['bundle'][3]) for q in candidates if q['f1']<=allowed),default=0)
        if verified>required_total:
            required_total=verified
            witness=next(q for q in candidates if q['f1']<=allowed and sum(q['bundle'][3])==verified)
            waves,_,_,add=witness['bundle']
            assign=[dict(round=r+1,truck=rt['truck'],visits=[dict(index=i,kits=rt['quantities'][i]) for i in rt['stops']],loadKits=rt['load'],vehicleType=rt['vehicleType'],capacityKits=rt['capacityKits']) for r,w in enumerate(waves) for rt in w if rt['load']]
            p0prime=dict(p0prime,totalKits=verified,plannedAdditions=add,assignment=assign,f1=witness['f1'],fromP0=False,routeWitnessTotalKits=verified,
                maxCertifiedReduced=verified==p0prime.get('upperBoundKits'),
                status='route_witness_upper_bound' if verified==p0prime.get('upperBoundKits') else 'route_witness_incumbent')
    within=[opt for opt in candidates if opt['f1']<=allowed and sum(opt['bundle'][3])==required_total]
    # Rev32 F3-oriented allocation search is independent of previous route seeds.
    # Its terminal-only relaxed objective gives a certified conditional lower bound.
    from rev32_route_refinement import allocation_search
    f3_lower,allocation_seeds=allocation_search(route_clean,mat,required_total,allowed-1e-7)
    for horizon,quantities in allocation_seeds:
        try:
            short=dict(route_clean,rounds=horizon)
            alt,mt,counts,actual=build_route_plan(short,quantities,mat)
            if horizon<c['rounds']:
                for r in range(horizon,c['rounds']):
                    alt.append([dict(rt,round=r+1,stops=[],quantities={},load=0) for rt in alt[0]])
            q=_checked_route_candidate(route_clean,'independent-f3-allocation-seed',(alt,mt,counts,actual))
            if q['f1']<=allowed and sum(actual)==required_total:
                candidates.append(q);within.append(q)
        except (KitInputError,ValueError):continue
    # Independent seeds: change dispatch order and early-shortage priority, not the
    # operating constraints or score. In particular explore different first-wave
    # allocations instead of only reversing already assigned tours.
    vectors=[]
    for q in sorted(within,key=lambda z:(z['f3'],z['f2']))[:3]+sorted(within,key=lambda z:(z['f2'],z['f3']))[:3]:
        v=q['bundle'][3]
        if v not in vectors:vectors.append(v)
    for _,v in allocation_seeds:
        if v not in vectors:vectors.append(v)
    for v in vectors[:4]:
        for policy in ('early','near'):
            try:
                b=build_route_plan(route_clean,v,mat,policy=policy)
                q=_checked_route_candidate(route_clean,'independent-dispatch-'+policy,b)
                if q['f1']<=allowed and sum(b[3])==required_total:
                    candidates.append(q);within.append(q)
            except (KitInputError,ValueError):continue
    # Lower bound on F2: mandatory distinct representative stops and total unloading
    # work divided by fleet size, plus at least one loading operation. No road cost
    # is assumed, so the bound stays valid even for a nonmetric time matrix.
    mandatory_points={getattr(mat,'point_keys',None)[i] if getattr(mat,'point_keys',None) is not None else i for i,r in enumerate(c['rows']) if not r['visited'] and r['remaining']>=c['delta']}
    f2_lower=loading+(prep*len(mandatory_points)+unloading*required_total)/c['trucks']
    # Search real alternate round assignments / visit orders without changing
    # the stock, F1 bound, horizon, capacities, or user-defined constraints.
    def metrics_key(q):
        return (round(q['f2'],2),round(q['f3'],6),round(q['f1'],6))
    before_local=len(within)
    local_attempts=0
    if within:
        seeds=list({id(q):q for q in (sorted(within,key=lambda q:(q['f2'],q['f3']))[:2]+sorted(within,key=lambda q:(q['f3'],q['f2']))[:2])}.values())
        keys={metrics_key(q) for q in within}
        for seed in seeds:
            base,mt,counts,actual=seed['bundle']
            options=[]
            for r,wave in enumerate(base):
                for t,rt in enumerate(wave):
                    if not rt['stops']:continue
                    for rr in (r-1,r+1):
                        if not 0<=rr<len(base):continue
                        dest=base[rr][t]
                        if rt['hub']!=dest['hub']:continue
                        ordered=sorted(rt['stops'],key=lambda i:(-route_clean['rows'][i]['urgency'],-rt['quantities'][i],i))
                        for i in ordered[:2]+ordered[-2:]:
                            qty=rt['quantities'][i]
                            if dest['load']+qty>dest['capacityKits'] or any(i in other['quantities'] for other in base[rr]):continue
                            options.append(('shift',r,t,rr,i))
                    if len(rt['stops'])>=3:
                        options.append(('reverse',r,t,0,0))
                        options.append(('relocate',r,t,0,0))
            options=list(dict.fromkeys(options));random.Random(27).shuffle(options)
            for kind,r,t,rr,i in options[:64]:
                local_attempts+=1
                alt=copy.deepcopy(base);src=alt[r][t]
                if kind=='shift':
                    dest=alt[rr][t];qty=src['quantities'].pop(i)
                    src['stops'].remove(i);src['load']-=qty
                    _,pos=insert_best(dest,i,mt);dest['stops'].insert(pos,i)
                    dest['quantities'][i]=qty;dest['load']+=qty
                    improve_2opt(src,mt);improve_2opt(dest,mt)
                elif kind=='reverse':src['stops'].reverse()
                else:
                    # Alternative route order, relevant even with one allowed round.
                    src['stops'].append(src['stops'].pop(0))
                try:q=_checked_route_candidate(route_clean,'local-'+kind,(alt,mt,counts,actual))
                except KitInputError:continue
                candidates.append(q)
                if q['f1']<=allowed and sum(q['bundle'][3])==required_total:
                    k=metrics_key(q)
                    within.append(q);keys.add(k)

    # Multi-budget search over feasible cross-truck and cross-round exchanges.
    # A swap remains available even when both trucks are nearly full. Keep
    # total B fixed; every candidate is independently validated by the scheduler.
    epsilon_attempts=0
    if within:
        fast=min(within,key=lambda q:(q['f2'],q['f3']))
        early=min(within,key=lambda q:(q['f3'],q['f2']))
        start=fast['f2'];end=max(start+30,early['f2'])
        limits=sorted(set([start,start+7.5,start+15,start+30,end]))
        rng=random.Random(32030)
        for limit in limits:
            seed=min((q for q in within if q['f2']<=limit+1e-8),key=lambda q:(q['f3'],q['f2'],representative_key(q)))
            for iteration in range(2):
                base,mt,counts,actual=seed['bundle']; options=[]
                locations=[(r,t,rt) for r,w in enumerate(base) for t,rt in enumerate(w)]
                present=[{i for rt in wave for i in rt['stops']} for wave in base]
                def need(i):return route_clean['rows'][i]['urgency']*shortage(route_clean['rows'][i],0,c['a'])
                for ix,(r,t,src) in enumerate(locations):
                    if not src['stops']:continue
                    ids=sorted(src['stops'],key=lambda i:(-need(i),i)); ids=list(dict.fromkeys(ids[:3]+ids[-3:]))
                    for rr,tt,dst in locations:
                        if (rr,tt)==(r,t) or dst['hub']!=src['hub']:continue
                        # Try both earlier and later rounds and other vehicles.
                        for i in ids:
                            qi=src['quantities'][i]
                            if (rr==r or i not in present[rr]) and i not in dst['quantities'] and dst['load']+qi<=dst['capacityKits']:
                                options.append((r,t,rr,tt,i,None))
                            if (rr,tt)<(r,t) or not dst['stops']:continue
                            js=sorted(dst['stops'],key=lambda j:(need(j),j)); js=list(dict.fromkeys(js[:2]+js[-2:]))
                            for j in js:
                                qj=dst['quantities'][j]
                                if i==j or (r!=rr and (i in present[rr] or j in present[r])):continue
                                if src['load']-qi+qj>src['capacityKits'] or dst['load']-qj+qi>dst['capacityKits']:continue
                                options.append((r,t,rr,tt,i,j))
                rng.shuffle(options)
                # Favor moving more urgent supply earlier, retaining a sample
                # of neutral and opposite exchanges for time minimization.
                def priority(o):
                    r,t,rr,tt,i,j=o
                    return -(r-rr)*(need(i)-(need(j) if j is not None else 0))
                ranked=sorted(options,key=priority)
                selected=list(dict.fromkeys(ranked[:16]+options[:16]))
                improved=seed
                for r,t,rr,tt,i,j in selected:
                    epsilon_attempts+=1;alt=copy.deepcopy(base);src=alt[r][t];dst=alt[rr][tt]
                    qi=src['quantities'].pop(i);src['stops'].remove(i);src['load']-=qi
                    if j is not None:
                        qj=dst['quantities'].pop(j);dst['stops'].remove(j);dst['load']-=qj
                        _,pos=insert_best(src,j,mt);src['stops'].insert(pos,j);src['quantities'][j]=qj;src['load']+=qj
                    _,pos=insert_best(dst,i,mt);dst['stops'].insert(pos,i);dst['quantities'][i]=qi;dst['load']+=qi
                    improve_2opt(src,mt);improve_2opt(dst,mt)
                    try:q=_checked_route_candidate(route_clean,'epsilon-cross-vehicle-exchange',(alt,mt,counts,actual))
                    except KitInputError:continue
                    if q['f1']>allowed or sum(q['bundle'][3])!=required_total:continue
                    candidates.append(q);within.append(q)
                    if q['f2']<=limit+1e-8 and (q['f3'],q['f2'],representative_key(q))<(improved['f3'],improved['f2'],representative_key(improved)):improved=q
                if improved is seed:break
                seed=improved
    # Reoptimize integer delivery quantities on a verified route skeleton
    # under explicit F2 epsilon budgets. This also works for a single used
    # wave (whole-stop neighborhood moves alone cannot improve such cases).
    quantity_attempts=0
    if within:
        from rev32_route_refinement import refine
        fast=min(within,key=lambda q:q['f2']);slow=min(within,key=lambda q:(q['f3'],q['f2']))
        for seed in list({id(q):q for q in (fast,slow,min((q for q in within if q['f2']<=fast['f2']+15+1e-8),key=lambda q:(q['f3'],q['f2'])))}.values()):
            for budget in sorted(set([seed['f2'],seed['f2']+15,seed['f2']+30])):
                quantity_attempts+=1
                try:
                    bundle=refine(route_clean,seed['bundle'],required_total,allowed-1e-7,budget,route_drive,handling)
                    if bundle is None:continue
                    q=_checked_route_candidate(route_clean,'epsilon-fixed-route-milp',bundle)
                except (KitInputError,ValueError,TimeoutError):continue
                if q['f1']<=allowed and sum(q['bundle'][3])==required_total and q['f2']<=budget+1e-5:
                    within.append(q);candidates.append(q)
    # Rev32 adaptive epsilon sweep: solve F3 under an explicit F2 cap,
    # then solve F2 under the achieved F3 cap. Repeat at tighter bounds.
    # The city problem uses a restricted set of route skeletons; every
    # solution is independently scheduled and verified. Never fabricate a point.
    from rev32_route_refinement import adaptive_sweep,joint_route_sweep
    deep=(data or {}).get('p2SearchLevel')=='deep'
    joint_stats=joint_route_sweep(route_clean,within,candidates,required_total,allowed,route_drive,handling,_checked_route_candidate,max_skeletons=20 if deep else 10)
    adaptive_stats=adaptive_sweep(route_clean,within,candidates,required_total,allowed,
        route_drive,handling,_checked_route_candidate)
    # A single finite-pool winner is not a certificate of a one-point frontier.
    # Automatically widen the route set once within the same run, keeping all
    # verified plans. The operator does not need to click repeatedly.
    extra_stats=None
    if within and len(epsilon_front(within))==1 and not deep:
        extra_stats=joint_route_sweep(route_clean,within,candidates,required_total,allowed,route_drive,handling,_checked_route_candidate,max_skeletons=24)
        adaptive_extra=adaptive_sweep(route_clean,within,candidates,required_total,allowed,route_drive,handling,_checked_route_candidate)
        extra_stats['adaptive']=adaptive_extra
    if not within:
        actual_best=max((sum(opt['bundle'][3]) for opt in candidates if opt['f1']<=allowed),default=0)
        if all_stock:
            raise KitInputError(f'全量配送 {required_total}人日分の計画を確認できませんでした。'
                f' P0′暫定配送量：{p0prime["totalKits"]}人日分、経路・時間・配分評価を検証済みの最大候補：{actual_best}人日分。'
                ' 探索した候補の結果であり、全量配送が不可能という証明ではありません。'
                ' 配分の調整幅・拠点在庫・車両・配送回数・作業時間をご確認ください。'
                + (' 経路探索：'+' / '.join(candidate_errors)[:180] if candidate_errors else ''))
        raise KitInputError('配送量 '+str(required_total)+'人日分と配分条件を満たす経路を確認できませんでした。'+' / '.join(candidate_errors)[:180])
    # Paper F2 = sum of round makespans first; cumulative shortage F3 and F1
    # distinguish otherwise-equal plans. This is a HEURISTIC lexicographic
    # candidate comparison, not global multiobjective Pareto optimization.
    # Rev32 epsilon constraints and secondary selection, applied to the
    # finite verified route pool. Global city Pareto completeness is unproven.
    front=epsilon_front(within)
    # Actual distinct plans and objective points, not the number of solver calls.
    def plan_signature(q):
        return tuple(tuple((rt['hub'],tuple((i,rt['quantities'][i]) for i in rt['stops'])) for rt in w) for w in q['bundle'][0])
    search_diagnostics=dict(uniquePlans=len({plan_signature(q) for q in within}),distinctF3=len({round(q['f3'],8) for q in within}),distinctF2=len({round(q['f2'],8) for q in within}),minUsedRounds=min(sum(any(rt['load'] for rt in w) for w in q['bundle'][0]) for q in within),maxUsedRounds=max(sum(any(rt['load'] for rt in w) for w in q['bundle'][0]) for q in within),capacityLowerRounds=floor_rounds,extraSearch=extra_stats)
    pareto_front=list(front)
    reference_ids=set()
    front.sort(key=lambda q:(q['f2'],q['f3'],q['f1']))
    fastest=min(q['f2'] for q in front)
    recommended_plan=choose_plan(front)
    recommended=next(i for i,q in enumerate(front) if q is recommended_plan)
    pareto=[dict(method=q['method'],f1=round(q['f1'],6),f2=round(q['f2'],3),f3=round(q['f3'],6)) for q in pareto_front]
    def serialize(best,candidate_id):
        assignment_method=best['method']
        routes,mat,truck_counts,actual=best['bundle']
        scheduled_round_times,scheduled_visits=schedule_and_check(c,routes,mat)
        score=best['f1'];gap=max(0.,score-p1['f1'])
        bound_satisfied=bool(score<=float(p0['f1Feasible'])+delta_f1+1e-5)
        certified_basic=bool(p0.get('certified') and bound_satisfied)
        p2_better_than_p0=score+1e-6<float(p0['f1Feasible'])
        p2_eta_upper=min(float(p0['etaUpperBound']),gap)
        wave_times=[];real_routes=[];round_f3=[]
        cum=[0]*len(c['rows']);active_vehicles=set()
        for r,wave in enumerate(routes):
            timed=[]
            for rt in wave:
                if not rt['stops']:continue
                active_vehicles.add(rt['truck'])
                clock=scheduled_visits[r][rt['truck']][2];cur=rt['hub'];stops=[]
                absolute_arrivals=dict(scheduled_visits[r][rt['truck']][0])
                for k in rt['stops']:
                    clock+=mat[cur][k+2]
                    q=rt['quantities'][k]
                    arrival=absolute_arrivals[k] - sum(scheduled_round_times[:r])
                    clock=max(clock,arrival)
                    clock+=prep*stop_start(mat,cur,k)+unloading*q
                    cum[k]+=q
                    stops.append(dict(index=k,name=c['rows'][k]['name'],kits=q,arrivalMin=round(arrival,2),
                                      lat=route_clean['rows'][k]['lat'],lng=route_clean['rows'][k]['lng'],
                                      deliveryPoint=route_clean['rows'][k].get('deliveryPointName',c['rows'][k]['name']),
                                      afterRate=round((c['rows'][k]['stock']+cum[k])/max(1,c['rows'][k]['demand']),5)))
                    cur=k+2
                outbound_min,return_min=route_drive_breakdown(rt['stops'],rt['hub'],mat)
                # All visits finished is NOT operation completion: the truck must
                # return to its loading hub before it can serve the next round.
                last_shelter_departure=clock
                clock+=return_min
                handling_min=scheduled_visits[r][rt['truck']][2]+prep*stop_count(rt['stops'],mat)+unloading*rt['load']
                if abs(clock-scheduled_visits[r][rt['truck']][1])>1e-5:
                    raise KitInputError('訪問時間帯と帰着所要時間の計算が一致しません。')
                real_routes.append(dict(round=r+1,truck=rt['truck'],hub=rt['hub'],hubName=HUBS[rt['hub']]['name'],
                    kits=rt['load'],capacityKits=rt['capacityKits'],vehicleType=rt['vehicleType'],timeMin=round(clock,3),stops=stops,
                    outboundDriveMin=round(outbound_min,3),returnDriveMin=round(return_min,3),
                    totalDriveMin=round(outbound_min+return_min,3),handlingMin=round(handling_min,3),
                    departLastShelterMin=round(last_shelter_departure,3),returnToHubMin=round(clock,3),
                    routeClosure='hub-to-hub',
                    lat=HUBS[rt['hub']]['lat'],lng=HUBS[rt['hub']]['lng']))
                timed.append(clock)
            wave_times.append(max(timed,default=0.))
            # Rev32 F3: maximum urgency-weighted shortage at each intermediate round.
            if r<len(routes)-1:
                active=[i for i,row in enumerate(c['rows']) if row['remaining']>=c['delta']]
                round_f3.append(max((row['urgency']*shortage(row,cum[i],c['a'])
                                      for i,row in enumerate(c['rows']) if i in active),default=0.))
        f2=sum(wave_times);total_time=f2
        terminal_U=sum(shortage(row,cum[i],c['a'])
                      for i,row in enumerate(c['rows']) if row['remaining']>=c['delta'])
        f3=sum(round_f3)+len(routes)*terminal_U
        if abs(f2-best['f2'])>1e-5 or abs(f3-best['f3'])>1e-5 or abs(total_time-best['totalMinutes'])>1e-5:
            raise KitInputError('P2のF2・F3評価に不一致があります。')
        validate_plan(route_clean,routes,actual)
        results=[dict(index=i,name=row['name'],targetRate=row['targetRate'],targetQuotaKits=quotas(c['rows'])[i],demandKits=row['demand'],stockKits=row['stock'],
                      deliveredKits=actual[i],coverageBefore=round(row['stock']/max(1,row['demand']),5),
                      coverageAfter=round((row['stock']+actual[i])/max(1,row['demand']),5),
                      visits=sum(i in rt['quantities'] for wave in routes for rt in wave),
                      originalLat=row['lat'],originalLng=row['lng'],
                      deliveryPoint=route_clean['rows'][i].get('deliveryPointName',row['name']),
                      lat=route_clean['rows'][i]['lat'],lng=route_clean['rows'][i]['lng'])
                 for i,row in enumerate(c['rows'])]
        used_hub=[sum(rt['kits'] for rt in real_routes if rt['hub']==h) for h in range(2)]
        return dict(p2AlgorithmRevision=107,allocationPolicy=TARGET_FIRST,targetQuota=quotas(c["rows"]),excessConstraintVerified=True,p2SearchDiagnostics=search_diagnostics,p2FrontComplete=False,p2TotalPolicy=('all' if all_stock else 'prime'),p2SearchScope='joint-route-columns-and-adaptive-epsilon',p2AdaptiveEpsilon=adaptive_stats,p2JointRouteEpsilon=joint_stats,p2SearchLevel=('deep' if deep else 'standard'),f2LowerBoundMinutes=f2_lower,f3LowerBound=f3_lower,f3ConditionalOptimal=(f3_lower is not None and abs(best['f3']-f3_lower)<=1e-6),p2IndependentAllocationSeedCount=len(allocation_seeds),f3Sigma=best['f3s'],totalTravelMinutes=best['travel'],shortfallIntegral=best['D'],p2LocalSearchAttempts=local_attempts,p2EpsilonAttempts=epsilon_attempts,p2QuantityEpsilonAttempts=quantity_attempts,p2BeforeLocalCount=before_local,p2UniqueMetricCount=len({metrics_key(q) for q in within}),p2ParetoCount=len(pareto_front),p2ComparisonType=('reference' if id(best) in reference_ids else 'pareto' if any(best is q for q in pareto_front) else 'fairness'),candidateId=candidate_id,recommendedId=recommended+1,p0Prime=p0prime,p0PrimeRequiredKits=required_total,
            p0PrimeTotalSatisfied=(sum(actual)==required_total),
            p0PrimeModelStatus=p0prime['status'],preservedFacilityEvaluation=True,deliveryPointCount=len(set(r.get('deliveryPointName',r['name']) for r in route_clean['rows'])),p0Reused=p0_reused,p2CandidateCount=len(candidates),
            p2WithinBoundCount=len(within),p2CandidatePareto=pareto,p2UrgencyWeightedF3=True, p2F3Formula='rev32_max_shortfall_plus_R_terminal_U',
            p2SelectionRule='探索候補内でF3最小（同値ならF2最小）を推奨。全体最適性は未証明。',
            p2ImprovesEtaBound=p2_better_than_p0,p2BestVerifiedEtaUpperBound=p2_eta_upper,
            status=('basic_p0_bound_within_tolerance' if certified_basic else
                            'basic_p0_incumbent_bound' if bound_satisfied else
                            'p0_not_certified_or_bound_not_met'),
            isValidatedP2=False,isValidatedBasicP2=certified_basic,
            verifiedRouteConstraints=True,hubStockKits=c.get('hubStockKits'),maxRoundMinutes=c.get('maxRoundMinutes'),maxTotalMinutes=c.get('maxTotalMinutes'),
            loadingParallel=c.get('loadingParallel'),visitWindowsCount=len(c.get('visitWindows') or {}),
            p0BoundSatisfied=bound_satisfied,isGloballyOptimal=False,
            solver='Rev32 allocation + restricted route-column MILP / adaptive epsilon search (not globally certified)',
            assignmentMethod=assignment_method,roadTimeSource=matrix_source or 'manhattan-20kmh',
            roadTimeNote=matrix_note or ('Google道路時間行列による参考評価' if driving_matrix is not None else 'マンハッタン距離÷20km/hによる暫定推定'),
            minimumRequiredKits=c['delta']*p1['mandatory'],
            mandatoryShelters=p1['mandatory'],microShelters=sum(0<row['remaining']<c['delta'] for row in c['rows']),
            zeroDemandShelters=sum(row['demand']==0 for row in c['rows']),
            message=('配送ルートの積載量・拠点別在庫・時間条件を検証済み。経路最適性は未証明。' if certified_basic else
                     '基本P0の実行可能な評価上界内で配送案を構成。P0最小ギャップの証明・経路最適性は未確認。' if bound_satisfied else
                     'P0の配分評価上限を守る経路のみ確定。'),
            f1Star=p1['f1'],f1Route=score,etaAssumed=p0.get('etaUpperBound'),
            etaStar=p0.get('etaStar'),p0=p0,p2DeltaF1=delta_f1,f1Excess=gap,
            rho=c['rho'],targetRate=c['a'],
            selectionF2=f2,selectionF3=f3,f2Minutes=round(f2,2),totalCompletionMinutes=round(total_time,2),f2Definition='sum_round_makespan',
            longestRoundMinutes=round(max(wave_times,default=0.),2),f3=round(f3,6),f3ByRound=[round(x,6) for x in round_f3],
            usedRounds=sum(x>0 for x in wave_times),maxRounds=c['rounds'],usedTrucks=len(active_vehicles),
            trucksConfigured=c['trucks'],fleet=c['fleet'],trucksByHub=truck_counts,hubOutgoingKits=used_hub,
            visitedShelters=sum(r['visits']>0 for r in results),shelterCount=len(results),
            deliveredKits=sum(actual),availableKits=c['available'],
            roundTimesMinutes=[round(x,2) for x in wave_times],
            routes=real_routes,shelters=results,hubs=HUBS,
            assumptions={'kit':'レトルトご飯3食＋飲料水500ml6本','truckKg':'2t・4t','fleet':c['fleet'],'kitKg':KIT_KG,
                'truckKits':TRUCK_CAP_KITS,'loadingMin':loading,'shelterPrepMin':prep,
                'unloadingMinPerKit':unloading,'roadSpeedKmh':ROAD_SPEED_KMH,
                'travel':(matrix_note or '入力道路時間行列' if driving_matrix is not None else '市街地（マンハッタン）距離÷一般道想定20km/h：実道路のルート・到着時間ではない'),
                'hubStocks':('入力した拠点別シナリオ在庫を車両出庫に適用' if c.get('hubStockKits') is not None else '総量から二拠点へ仮割当：実拠点在庫は未確認'),
                'arrival':'各車両は出発拠点に必ず帰着。F2は各配送回の最長帰着時間の合計（論文式(44)）。最長の1回は別表示',
                'eta':'施設別F1は統合前の施設ごとに評価し、P0で得られた上界を遵守。最適性は未証明の場合あり。',
                'deliveryGroups':'代表点は配送の訪問座標のみ変更。複数施設の総需要・配分評価は統合しない。同一代表点への連続訪問は固定作業を1回とし、施設ごとの荷卸し量を計算。',
                'stage':'実績確定後は次期P1→P0→P2を再計算。避難者数は実績データがなければ据置' })

    alternatives=[serialize(q,i+1) for i,q in enumerate(front)]
    result=dict(alternatives[recommended])
    # Shared fields are kept once in the parent response; each selectable plan has its own routes and evaluation.
    shared=('p0','p0Prime','assumptions','hubs','fleet','p2CandidatePareto')
    result['p2Alternatives']=[{k:v for k,v in q.items() if k not in shared} for q in alternatives]
    return result
