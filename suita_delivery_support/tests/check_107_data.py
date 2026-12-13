"""Portable sanity checks for the 107 representative point scenario."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from suita107_model import basic_info, plan, replan
src=basic_info();ps=src['points']
assert len(ps)==107
assert len({n for p in ps for n in p['members']})==123
assert sum(len(p['members'])>1 for p in ps)==13
assert sum(p['demand_boxes'] for p in ps)==7689
for condition in 'ABC':
 for policy in ('balanced','early','time'):
  output=plan(condition,policy)
  assert sum(x['boxes'] for x in output['routes'])==output['total_boxes']
  assert output['total_boxes']==sum(output['scenario']['stock'].values())
  assert all(r['boxes']<=100 for r in output['routes'])
for k in (1,2,3):
 out=replan('A','balanced',k,{'D1':381,'D2':387})
 assert sum(p['total_boxes'] for p in out['point_allocations'])==out['total_boxes']
print('107配送代表点: 入力データ・配分・配送・追加補給の整合性 OK')
