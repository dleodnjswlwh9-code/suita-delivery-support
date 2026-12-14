"""Provided OSM matrix: exact representative mapping, no assumed priority roads."""
import csv,io,math,zipfile
from pathlib import Path
from functools import lru_cache
from kit_planning import KitInputError
@lru_cache(maxsize=1)
def source():
    with zipfile.ZipFile(Path(__file__).parent/'data/suita_107_source.zip') as z:
        def read(name):return list(csv.reader(io.StringIO(z.read('suita_107/'+name).decode('utf-8-sig'))))
        points=list(csv.DictReader(io.StringIO(z.read('suita_107/points.csv').decode('utf-8-sig'))))
        table=read('time_osm_min.csv')
    ids=table[0][1:];matrix={r[0]:[float(v) for v in r[1:]] for r in table[1:]}
    if len(ids)!=109 or set(ids)!=set(matrix) or any(len(v)!=len(ids) or any(not math.isfinite(t) or t<0 for t in v) for v in matrix.values()):raise KitInputError('提供道路時間行列が不正です。')
    return points,ids,matrix

def road_times(delivery_points):
    if not isinstance(delivery_points,list) or not delivery_points:raise KitInputError('提供道路行列には107代表点の対応が必要です。')
    points,ids,matrix=source();index={k:i for i,k in enumerate(ids)};selected=['D1','D2']
    for p in delivery_points:
        try:lat,lng=float(p['lat']),float(p['lng'])
        except (TypeError,ValueError,KeyError):raise KitInputError('代表点座標が不正です。')
        matches=[q['id'] for q in points if abs(float(q['lat'])-lat)<1e-6 and abs(float(q['lon'])-lng)<1e-6]
        if len(matches)!=1:raise KitInputError('提供道路行列に一致する代表点がありません。')
        selected.append(matches[0])
    return [[matrix[a][index[b]] for b in selected] for a in selected]
