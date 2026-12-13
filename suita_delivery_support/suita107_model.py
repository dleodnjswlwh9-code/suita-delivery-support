"""Suita 107 representative-point scenario (research-facing, deterministic heuristic).

The uploaded data defines 107 consolidated delivery representatives covering 123 IDs.
This implementation intentionally never presents its deterministic scheduling heuristic as
an exact MILP solution or Rev32 optimizer result.
"""
from __future__ import annotations
from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import csv
import math

DIR = Path(__file__).resolve().parent / 'data' / 'suita107'
ROUNDS = 3
CAPACITY = 100


def _rows(filename):
    with (DIR / filename).open(encoding='utf-8-sig', newline='') as stream:
        return list(csv.DictReader(stream))


def _num(v, default=0):
    try:
        return float(v)
    except (ValueError, TypeError):
        return default


@lru_cache(maxsize=1)
def source():
    points = []
    for row in _rows('points.csv'):
        points.append({
            'idx': int(row['idx']), 'id': int(row['id']), 'name': row['name'],
            'depot': row['depot'], 'lat': float(row['lat']), 'lon': float(row['lon']),
            'area': row['area'], 'school': row['school'],
            'members': [int(x) for x in row['member_ids'].split(';')],
            'capacity_persons': int(row['capacity_persons']),
            'demand_boxes': int(row['demand_boxes']),
            'gamma': float(row['gamma_v3']),
            'gdea_rank': int(row['gdea_rank']),
            'target_rate': float(row['a1']),
            'target_individual': float(row['a2_individual']),
            'high_urgency': int(row['high_urgency28']) == 1,
        })
    depots = [{
        'id': r['id'], 'name': r['name'],
        'lat': float(r['lat']), 'lon': float(r['lon']),
        'demand_boxes': int(r['demand_boxes']),
        'n_points': int(r['n_points']),
    } for r in _rows('depots.csv')]
    scenarios = {
        r['condition']:{
            'condition':r['condition'], 'stock_ratio':float(r['stock_ratio']),
            'target_rate':float(r['a_initial']),
            'stock':{'D1':int(r['stock_D1']), 'D2':int(r['stock_D2'])},
            'vehicles':{'D1':int(r['vehicles_D1']), 'D2':int(r['vehicles_D2'])},
            'failed_vehicles':{'D1':int(r['failed_vehicles_D1']), 'D2':int(r['failed_vehicles_D2'])}
        } for r in _rows('supply.csv')
    }
    times={}
    rows=_rows('time_osm_min.csv')
    for r in rows:
        key=str(r['from\\to'])
        times[key]={col:float(val) for col,val in r.items() if col != 'from\\to' and val}
    members=[member for p in points for member in p['members']]
    if len(points)!=107 or len(members)!=123 or len(set(members))!=123 or sum(p['demand_boxes'] for p in points)!=7689:
        raise RuntimeError('107 representative dataset did not pass basic integrity checks')
    for depot in depots:
        owned=[p for p in points if p['depot']==depot['id']]
        if len(owned)!=depot['n_points'] or sum(p['demand_boxes'] for p in owned)!=depot['demand_boxes']:
            raise RuntimeError('Hub totals mismatch in uploaded CSVs')
    ids=['D1','D2'] + [str(p['id']) for p in points]
    if set(times)!=set(ids) or any(set(times[n])!=set(ids) for n in ids):
        raise RuntimeError('Road-time matrix labels do not match the 107 representatives')
    return {'points':points,'depots':depots,'scenarios':scenarios,'times':times,
            'summary':{'raw_shelters':123,'delivery_points':107,'merged_groups':sum(len(p['members'])>1 for p in points),
                       'demand_boxes':7689,'vehicle_capacity':CAPACITY,'max_rounds':ROUNDS,'depot_count':2}}


def basic_info():
    s=source()
    return {key:s[key] for key in ('points','depots','scenarios','summary')}


def _allocate(points, available, policy='balanced'):
    """Integer largest-remainder fair-share allocation with demand caps.

    This is a heuristic and not the original multiobjective allocation MILP.
    """
    remaining=max(0,int(available))
    total=sum(p['remaining'] for p in points)
    if total==0 or remaining==0:return {p['id']:0 for p in points}
    remaining=min(remaining,total)
    result={p['id']:0 for p in points}
    active=[p for p in points if p['remaining']>0]
    while remaining and active:
        if policy=='early':
            weights={p['id']:p['remaining']*max(0.1,p['gamma']) for p in active}
        elif policy=='time':
            weights={p['id']:p['remaining'] for p in active}
        else:
            weights={p['id']:p['remaining']*(0.90+0.10*max(0,p['gamma'])) for p in active}
        denom=sum(weights.values()) or 1
        shares={p['id']:remaining*weights[p['id']]/denom for p in active}
        done=0
        for p in active:
            count=min(p['remaining']-result[p['id']],int(shares[p['id']]))
            count=max(0,count)
            result[p['id']]+=count;done+=count
        remaining-=done
        active=[p for p in active if result[p['id']]<p['remaining']]
        if not remaining or not active:break
        # Largest fractional remainders, then stable shelter identifier.
        for p in sorted(active,key=lambda x:(-(shares[x['id']]%1),-x['gamma'],x['id'])):
            if not remaining:break
            result[p['id']]+=1;remaining-=1
        active=[p for p in active if result[p['id']]<p['remaining']]
        if done==0 and not active:break
    return result


def _duration(route, times):
    if not route['stops']:return 0.0
    point=route['depot']; travel=0.0; unloading=0.0
    for stop in route['stops']:
        dest=str(stop['id'])
        travel+=times[point][dest]
        unloading+=5+0.5*stop['boxes']
        point=dest
    travel+=times[point][route['depot']]
    return round(5+travel+unloading,1)


def _routes(points, allocation, vehicles, depot, start_round, rounds, times, policy):
    # Sequential packing across each depot's fleet and each round.  Prioritize
    # urgency where requested, and avoid extra visits when possible.
    order=sorted((p for p in points if allocation.get(p['id'],0)>0),key=(
        (lambda p: (-p['gamma'],p['id'])) if policy=='early' else
        (lambda p: (-p['gamma'],p['id'])) if policy=='balanced' else
        (lambda p: (p['id'],))))
    slots=[{'round':start_round+r,'depot':depot,'vehicle':v+1,'stops':[], 'boxes':0}
           for r in range(rounds) for v in range(vehicles)]
    for point in order:
        left=allocation[point['id']]
        for slot in slots:
            if left<=0:break
            free=CAPACITY-slot['boxes']
            if free<=0:continue
            qty=min(free,left)
            slot['stops'].append({'id':point['id'],'name':point['name'],'boxes':qty})
            slot['boxes']+=qty
            left-=qty
        if left>0:
            raise ValueError('Not enough fleet capacity to assign all allocated boxes')
    routes=[]
    for slot in slots:
        if not slot['stops']:continue
        # Nearest-neighbour reordering within a vehicle route, using OSM times.
        remaining=list(slot['stops']); ordered=[];last=depot
        while remaining:
            nextstop=min(remaining,key=lambda s:(times[last][str(s['id'])],s['id']))
            remaining.remove(nextstop); ordered.append(nextstop);last=str(nextstop['id'])
        slot['stops']=ordered
        slot['minutes']=_duration(slot,times)
        routes.append(slot)
    return routes


def _build(points, stock, vehicles, start_round, rounds, policy):
    src=source();times=src['times']
    allocations={};routes=[]
    for hub in ['D1','D2']:
        ps=[p for p in points if p['depot']==hub]
        maxpossible=rounds*vehicles[hub]*CAPACITY
        allocations.update(_allocate(ps,min(stock[hub],maxpossible),policy))
        routes+=_routes(ps,allocations,vehicles[hub],hub,start_round,rounds,times,policy)
    round_summary=[]
    for rnd in range(start_round,start_round+rounds):
        entries=[r for r in routes if r['round']==rnd]
        duration=max((r['minutes'] for r in entries),default=0)
        round_summary.append({'round':rnd,'boxes':sum(r['boxes'] for r in entries),
                              'vehicles':len(entries),'duration_min':round(duration,1),
                              'destinations':len(set(stop['id'] for r in entries for stop in r['stops']))})
    allocated=sum(allocations.values())
    return {'allocated':allocations,'routes':routes,'rounds':round_summary,
            'total_boxes':allocated,'undispatched':sum(stock.values())-allocated,
            'completion_min':round(sum(r['duration_min'] for r in round_summary),1)}


def plan(condition='A', policy='balanced'):
    src=source()
    if condition not in src['scenarios']:raise ValueError('Unknown supply condition')
    if policy not in ('balanced','early','time'):raise ValueError('Unknown scheduling priority')
    scenario=src['scenarios'][condition]
    points=[{**p,'remaining':p['demand_boxes']} for p in src['points']]
    result=_build(points,scenario['stock'],scenario['vehicles'],1,ROUNDS,policy)
    rows=[]
    for p in points:
        count=result['allocated'].get(p['id'],0)
        rows.append({'id':p['id'],'name':p['name'],'depot':p['depot'],'members':p['members'],
                     'demand_boxes':p['demand_boxes'],'assigned_boxes':count,
                     'fulfilment_pct':round(count/max(1,p['demand_boxes'])*100,1),
                     'gamma':p['gamma'],'lat':p['lat'],'lon':p['lon']})
    result.update({'condition':condition,'priority':policy,'scenario':scenario,'points':rows,
                   'total_demand_boxes':sum(p['demand_boxes'] for p in points),
                   'method':'整数公平配分＋道路所要時間に基づく近傍順巡回（参考ヒューリスティック）',
                   'is_exact_optimized':False})
    return result


def replan(condition='A', policy='balanced', after_round=1, additional=None, next_priority='balanced'):
    if not isinstance(after_round,int) or after_round not in (1,2,3):raise ValueError('Select a round from 1 to 3')
    if next_priority not in ('balanced','early','time'):raise ValueError('Unknown priority')
    src=source()
    prior=plan(condition,policy)
    additions=additional or {'D1':0,'D2':0}
    if set(additions) != {'D1','D2'} or any(not isinstance(v,int) or v<0 or v>20000 for v in additions.values()):
        raise ValueError('Invalid replenishment quantities')
    used=defaultdict(int); delivered_by_hub=defaultdict(int)
    for r in prior['routes']:
        if r['round']>after_round:continue
        delivered_by_hub[r['depot']]+=r['boxes']
        for s in r['stops']:used[s['id']]+=s['boxes']
    points=[{**p,'remaining':max(0,p['demand_boxes']-used[p['id']])} for p in src['points']]
    stock={k:prior['scenario']['stock'][k]-delivered_by_hub[k]+additions[k] for k in ('D1','D2')}
    remaining_rounds=3-after_round if after_round<3 else 1
    next_start=after_round+1
    updated=_build(points,stock,prior['scenario']['vehicles'],next_start,remaining_rounds,next_priority)
    allroutes=[r for r in prior['routes'] if r['round']<=after_round]+updated['routes']
    summary=[r for r in prior['rounds'] if r['round']<=after_round]+updated['rounds']
    combined=defaultdict(int)
    for route in allroutes:
        for stop in route['stops']:combined[stop['id']]+=stop['boxes']
    return {'condition':condition,'origin_policy':policy,'after_round':after_round,'additional':additions,
            'planned_original':prior['total_boxes'], 'delivered_before':sum(delivered_by_hub.values()),
            'stock_before':{k:prior['scenario']['stock'][k]-delivered_by_hub[k] for k in ('D1','D2')},
            'stock_after':stock,'next_priority':next_priority,
            'routes':allroutes,'rounds':summary,
            'point_allocations':[{'id':p['id'],'name':p['name'],'depot':p['depot'],
                                  'delivered_boxes':used[p['id']],'new_boxes':updated['allocated'].get(p['id'],0),
                                  'total_boxes':combined[p['id']]} for p in src['points']],
            'total_boxes':sum(combined.values()),
            'remaining_stock':updated['undispatched'],
            'completion_min':round(sum(r['duration_min'] for r in summary),1),
            'method':prior['method'],'is_exact_optimized':False}
