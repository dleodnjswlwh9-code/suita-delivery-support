/* Same rules and tie tolerance as delivery_selection.py / Rev32 rolling_choose.m. */
(function(root){
  'use strict';
  const DEFAULT='urgency';
  function choose(front,priority=DEFAULT,timeKey='f2',gapKey='f3'){
    if(!Array.isArray(front)||!front.length)return null;
    if(!['time','urgency','balance','balanced'].includes(priority))throw Error('配送計画の優先基準を確認してください');
    const t=front.map(p=>Number(p[timeKey])),g=front.map(p=>Number(p[gapKey]));
    if(![...t,...g].every(Number.isFinite))throw Error('配送評価値が不正です');
    function scaled(x){const lo=Math.min(...x),hi=Math.max(...x);return x.map(v=>hi-lo>1e-12*Math.max(1,Math.abs(hi))?(v-lo)/(hi-lo):0);}
    let cols;
    if(priority==='time')cols=[t,g];
    else if(priority==='urgency')cols=[g,t];
    else {const a=scaled(t),b=scaled(g);cols=[a.map((x,i)=>(x+b[i])*.5),t,g];}
    const tol=1e-9*Math.max(1,...cols.flat().map(Math.abs));
    let ids=front.map((_,i)=>i);
    for(const col of cols){const best=Math.min(...ids.map(i=>col[i]));ids=ids.filter(i=>col[i]<=best+tol);}
    return front[ids[0]];
  }
  root.DeliverySelection={DEFAULT,choose};
  if(typeof module!=='undefined'&&module.exports)module.exports=root.DeliverySelection;
})(typeof window!=='undefined'?window:globalThis);
