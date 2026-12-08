(()=>{
'use strict';
const root=document.getElementById('matlab-comparison');
if(!root)return;
const cases=JSON.parse(document.getElementById('mc-data').textContent);
const $=id=>document.getElementById(id);
const DEFAULT_GAMMA=[1,1.7,1,1,1,1.2];
const state={
  targetMode:'fixed',
  fixedTarget:50,
  targets:[50,50,50,50,50,50],
  gamma:[...DEFAULT_GAMMA],
  delta:0.02,
  sigma:5,
  priority:'time',
  manualPlanId:null,
};
const fmt=(v,d=1)=>Number(v).toLocaleString('ja-JP',{maximumFractionDigits:d,minimumFractionDigits:(d===0?0:0)});
const gammaMode=()=>state.gamma.every(v=>Math.abs(Number(v)-Number(state.gamma[0]))<1e-9)?'uniform':'vary';
const same=(a,b)=>Math.abs(Number(a)-Number(b))<1e-9;
const activeCase=()=>cases.find(c=>same(c.config.delta,state.delta)&&Number(c.config.sigmaStop)===Number(state.sigma)&&((c.config.gamma.every(v=>same(v,1))?'uniform':'vary')===gammaMode()));
const selectedPlan=(c)=>{
  const front=c.result.front||[];
  if(!front.length)return null;
  const fastest=[...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
  const urgency=[...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
  const balance=[...front].filter(p=>p.f2<=fastest.f2+15+1e-9).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0] || fastest;
  const recommended = state.priority==='time' ? fastest : state.priority==='urgency' ? urgency : balance;
  return front.find(p=>p.id===state.manualPlanId) || recommended;
};
const priorityLabel=value=>({time:'配送時間優先',urgency:'早期供給優先',balance:'時間・早期供給の両立'}[value]||value);
const activeTargets=()=>state.targetMode==='fixed'?Array(6).fill(Number(state.fixedTarget)||0):state.targets.map(v=>Number(v)||0);
function switchButtons(groupId,current,attr='value'){
  $(groupId).querySelectorAll(`button[data-${attr}]`).forEach(btn=>{
    const on=String(btn.dataset[attr])===String(current);
    btn.classList.toggle('is-on',on);
    btn.setAttribute('aria-pressed',String(on));
  });
}
function renderEditableGrids(){
  $('r32-gamma-values').innerHTML=state.gamma.map((v,i)=>`<div class="r32-edit-cell"><label for="r32-gamma-${i+1}">避難所${i+1}</label><input id="r32-gamma-${i+1}" type="number" min="0.1" max="10" step="0.1" value="${v}"></div>`).join('');
  $('r32-target-list').innerHTML=state.targets.map((v,i)=>`<div class="r32-edit-cell"><label for="r32-target-${i+1}">避難所${i+1}</label><input id="r32-target-${i+1}" type="number" min="0" max="100" step="1" value="${v}"></div>`).join('');
  state.gamma.forEach((_,i)=>$('r32-gamma-'+(i+1)).addEventListener('input',()=>{
    state.gamma[i]=Number($('r32-gamma-'+(i+1)).value)||0;
    state.manualPlanId=null;
    render();
  }));
  state.targets.forEach((_,i)=>$('r32-target-'+(i+1)).addEventListener('input',()=>{
    state.targets[i]=Number($('r32-target-'+(i+1)).value)||0;
    renderPlanChart();
  }));
}
function buildScatterPlot(c,picked){
  const plot=$('r32-plot');
  const front=c.result.front||[];
  if(!front.length){plot.innerHTML='';return;}
  const W=900,H=520,L=90,R=36,T=48,B=84;
  const fastest=Math.min(...front.map(p=>p.f2));
  const slowest=Math.max(...front.map(p=>p.f2));
  const lowF3=Math.min(...front.map(p=>p.f3));
  const highF3=Math.max(...front.map(p=>p.f3));
  const X=v=>L+(v-fastest)/(Math.max(1e-9,slowest-fastest)||1)*(W-L-R);
  const Y=v=>H-B-(v-lowF3)/(Math.max(1e-9,highF3-lowF3)||1)*(H-T-B);
  let s=`<rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff" rx="8"/>`;
  const xTicks=5,yTicks=5;
  for(let i=0;i<=xTicks;i++){
    const val=fastest+(slowest-fastest)*i/xTicks; const x=X(val);
    s+=`<line x1="${x}" y1="${T}" x2="${x}" y2="${H-B}" stroke="#d6e5ec" stroke-width="1"/>`;
    s+=`<text x="${x}" y="${H-B+28}" font-size="17" text-anchor="middle" fill="#27495d">${fmt(val,1)}</text>`;
  }
  for(let i=0;i<=yTicks;i++){
    const val=lowF3+(highF3-lowF3)*i/yTicks; const y=Y(val);
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#d6e5ec" stroke-width="1"/>`;
    s+=`<text x="${L-14}" y="${y+5}" font-size="17" text-anchor="end" fill="#27495d">${fmt(val,2)}</text>`;
  }
  s+=`<line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#27495d" stroke-width="2"/>`;
  s+=`<line x1="${L}" y1="${T}" x2="${L}" y2="${H-B}" stroke="#27495d" stroke-width="2"/>`;
  s+=`<text x="${(L+W-R)/2}" y="${H-18}" font-size="19" text-anchor="middle" fill="#163e56" font-weight="800">配送時間（分）</text>`;
  s+=`<text x="22" y="${(T+H-B)/2}" font-size="19" text-anchor="middle" fill="#163e56" font-weight="800" transform="rotate(-90 22 ${(T+H-B)/2})">途中不足度</text>`;

  front.forEach(plan=>{
    const cx=X(plan.f2), cy=Y(plan.f3);
    const selected=plan.id===picked.id;
    const fill=selected?'#1686a0':'#ffffff';
    const stroke='#0f4b66';
    const r=selected?17:14;
    s+=`<g data-plan="${plan.id}" style="cursor:pointer"><circle cx="${cx}" cy="${cy}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="3"/><text x="${cx}" y="${cy+6}" font-size="16" text-anchor="middle" font-weight="900" fill="${selected?'#ffffff':'#0f4b66'}">${plan.id}</text></g>`;
  });
  s+=`<text x="${W-R}" y="24" font-size="16" text-anchor="end" fill="#36586d">点をクリックすると計画を切り替えます</text>`;
  plot.innerHTML=s;
  plot.querySelectorAll('[data-plan]').forEach(node=>node.addEventListener('click',()=>{
    state.manualPlanId=Number(node.getAttribute('data-plan'));
    render();
  }));
}
function roundRoutes(plan,round){return (plan.routes||[]).filter(route=>route.round===round);}
function renderPlanTable(c,picked){
  const front=c.result.front||[];
  $('r32-plan-table').innerHTML=front.map(plan=>{
    const selected=plan.id===picked.id;
    return `<tr><td>計画${plan.id}</td><td>${fmt(plan.f2,1)}分</td><td>${plan.total}箱</td><td><button type="button" class="r32-select-button ${selected?'is-on':''}" data-plan-select="${plan.id}">${selected?'選択中':'選択'}</button></td></tr>`;
  }).join('');
  $('r32-plan-table').querySelectorAll('[data-plan-select]').forEach(btn=>btn.addEventListener('click',()=>{
    state.manualPlanId=Number(btn.dataset.planSelect);
    render();
  }));
}
function renderPicked(c,picked){
  const front=c.result.front||[];
  const usedRounds=[1,2,3].filter(round=>roundRoutes(picked,round).length>0).length;
  const vehicleRuns=(picked.routes||[]).length;
  $('r32-count').textContent=`${front.length}計画`;
  $('r32-picked-name').textContent=`計画${picked.id}`;
  $('r32-total').textContent=`${picked.total}箱`;
  $('r32-f2').textContent=`${fmt(picked.f2,1)}分`;
  $('r32-rounds-used').textContent=`${usedRounds}回`;
  $('r32-vehicles').textContent=`${vehicleRuns}台`;
  const recommended=selectedPlan({...c, result:{...c.result}});
  const recommendedPlan = (()=>{
    const front2=c.result.front||[];
    const fastest=[...front2].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
    const urgency=[...front2].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
    const balance=[...front2].filter(p=>p.f2<=fastest.f2+15+1e-9).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0] || fastest;
    return state.priority==='time' ? fastest : state.priority==='urgency' ? urgency : balance;
  })();
  $('r32-reason').textContent = state.manualPlanId && picked.id!==recommendedPlan.id
    ? `手動で計画${picked.id}を選択中です。優先基準「${priorityLabel(state.priority)}」の推奨計画は計画${recommendedPlan.id}です。`
    : state.priority==='time'
      ? '最も早く完了する計画を表示しています。'
      : state.priority==='urgency'
        ? '途中不足度が最も小さい計画を表示しています。'
        : '最短時間から15分以内の中で、途中不足度が最も小さい計画を表示しています。';
}
function renderPlanChart(){
  const c=activeCase(); if(!c)return;
  const picked=selectedPlan(c); if(!picked)return;
  const svg=$('r32-bar-chart');
  const demand=c.config.demand || [30,20,10,10,10,10];
  const targets=activeTargets();
  const W=980,H=460,L=68,R=24,T=26,B=86;
  const chartW=W-L-R, chartH=H-T-B;
  const groupW=chartW/6;
  const barW=Math.min(26, groupW/5.2);
  const gap=barW*0.55;
  const roundPct=[1,2,3].map(round=>{
    const qty=Array(6).fill(0);
    roundRoutes(picked,round).forEach(route=>route.stops.forEach(stop=>{qty[stop.id-1]+=stop.qty;}));
    return qty.map((v,i)=>demand[i]>0?(v/demand[i]*100):0);
  });
  let s=`<rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff" rx="8"/>`;
  [0,25,50,75,100].forEach(v=>{
    const y=T+chartH-(v/100)*chartH;
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#d8e7ee" stroke-width="1"/>`;
    s+=`<text x="${L-10}" y="${y+5}" font-size="16" text-anchor="end" fill="#27495d">${v}</text>`;
  });
  s+=`<line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#27495d" stroke-width="2"/>`;
  s+=`<line x1="${L}" y1="${T}" x2="${L}" y2="${H-B}" stroke="#27495d" stroke-width="2"/>`;
  s+=`<text x="18" y="${(T+H-B)/2}" font-size="18" text-anchor="middle" fill="#163e56" font-weight="800" transform="rotate(-90 18 ${(T+H-B)/2})">配送率（%）</text>`;
  const colors=['#5fa6c7','#89c3dc','#b8dceb'];
  for(let i=0;i<6;i++){
    const center=L+groupW*(i+0.5);
    const startX=center-(barW*1.5+gap);
    const targetY=T+chartH-(Math.max(0,Math.min(100,targets[i]))/100)*chartH;
    s+=`<line x1="${center-groupW*0.32}" y1="${targetY}" x2="${center+groupW*0.32}" y2="${targetY}" stroke="#c24132" stroke-width="3" stroke-dasharray="8 5"/>`;
    for(let r=0;r<3;r++){
      const value=Math.max(0,Math.min(100,roundPct[r][i]||0));
      const x=startX+r*(barW+gap);
      const h=(value/100)*chartH;
      const y=T+chartH-h;
      s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="${colors[r]}" stroke="#31576b" stroke-width="1" rx="3"/>`;
      s+=`<text x="${x+barW/2}" y="${Math.max(T+14,y-6)}" font-size="14" text-anchor="middle" fill="#27495d">${fmt(value,0)}</text>`;
    }
    s+=`<text x="${center}" y="${H-B+28}" font-size="16" text-anchor="middle" fill="#23495e" font-weight="800">避難所${i+1}</text>`;
  }
  svg.innerHTML=s;
  const totals=[1,2,3].map(round=>roundRoutes(picked,round).reduce((sum,route)=>sum+route.total,0));
  $('r32-bars-summary').textContent=`計画${picked.id} ｜ 第1回 ${totals[0]}箱 ・ 第2回 ${totals[1]}箱 ・ 第3回 ${totals[2]}箱`;
  $('r32-round-details').innerHTML=[1,2,3].map(round=>{
    const routes=roundRoutes(picked,round);
    const total=routes.reduce((sum,route)=>sum+route.total,0);
    const names=[...new Set(routes.flatMap(route=>route.stops.map(stop=>`避難所${stop.id}`)))].join('、') || '配送なし';
    return `<tr><td>第${round}回</td><td>${total}箱</td><td>${routes.length}台</td><td>${fmt(picked.roundTimes[round-1]||0,1)}分</td><td>${names}</td></tr>`;
  }).join('');
}
function renderReplan(c,picked){
  const demand=c.config.demand || [30,20,10,10,10,10];
  const firstRoundQty=Array(6).fill(0);
  roundRoutes(picked,1).forEach(route=>route.stops.forEach(stop=>{firstRoundQty[stop.id-1]+=stop.qty;}));
  const delivered=firstRoundQty.reduce((a,b)=>a+b,0);
  const remainingNeed=demand.reduce((sum,v,i)=>sum+Math.max(0,v-firstRoundQty[i]),0);
  const remainingStock=Math.max(0,Number(c.config.stock||40)-delivered);
  $('r32-replan-metrics').innerHTML=[
    ['第1回の配送量',`${delivered}箱`],
    ['第1回後の残存在庫',`${remainingStock}箱`],
    ['第1回後の残り必要量',`${remainingNeed}箱`],
    ['次回の残り配送回数','2回'],
  ].map(([label,value])=>`<div><small>${label}</small><strong>${value}</strong></div>`).join('');
  $('r32-next-priority').value=state.priority;
  $('r32-replan-note').textContent=`第1回終了後に追加補給を反映し、残りの配送回数で再配分します。既定の追加補給量は15箱です。`;
}
function renderDetails(c,picked){
  $('r32-audit').innerHTML=[
    ['目標配分率', state.targetMode==='fixed' ? `${fmt(state.fixedTarget,0)}%` : '避難所別に設定'],
    ['緊急度の設定', gammaMode()==='uniform' ? '一律' : '避難所別'],
    ['配分の調整幅', `Δ=${state.delta}`],
    ['立ち寄り作業時間', `${state.sigma}分`],
    ['計画の配送時間', `${fmt(picked.f2,1)}分`],
    ['計画の配送量', `${picked.total}箱`],
    ['総訪問回数', `${picked.stopCount}回`],
    ['候補数', `${(c.result.front||[]).length}計画`],
  ].map(([label,value])=>`<div><small>${label}</small><strong>${value}</strong></div>`).join('');
  $('r32-route-details').innerHTML=(picked.routes||[]).map(route=>`<div class="r32-route-line"><b>第${route.round}回・車両${route.truck}</b>　${fmt(route.minutes,1)}分　拠点 → ${route.stops.map(stop=>`避難所${stop.id}（${stop.qty}箱）`).join(' → ')} → 拠点</div>`).join('');
}
function render(){
  switchButtons('r32-target-mode',state.targetMode,'mode');
  switchButtons('r32-sigma-stop',state.sigma);
  switchButtons('r32-delta',state.delta);
  switchButtons('r32-priority',state.priority);
  $('r32-target-fixed-wrap').hidden=state.targetMode!=='fixed';
  $('r32-target-list').hidden=state.targetMode!=='byShelter';
  const c=activeCase();
  if(!c){return;}
  const picked=selectedPlan(c);
  renderPicked(c,picked);
  buildScatterPlot(c,picked);
  renderPlanTable(c,picked);
  renderPlanChart();
  renderReplan(c,picked);
  renderDetails(c,picked);
}
$('r32-target-mode').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-mode]'); if(!btn)return;
  state.targetMode=btn.dataset.mode;
  render();
});
$('r32-target-fixed').addEventListener('input',()=>{state.fixedTarget=Number($('r32-target-fixed').value)||0; renderPlanChart(); renderDetails(activeCase(),selectedPlan(activeCase()));});
$('r32-sigma-stop').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  state.sigma=Number(btn.dataset.value); state.manualPlanId=null; render();
});
$('r32-delta').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  state.delta=Number(btn.dataset.value); state.manualPlanId=null; render();
});
$('r32-priority').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  state.priority=btn.dataset.value; state.manualPlanId=null; render();
});
$('r32-gamma-default').addEventListener('click',()=>{state.gamma=[...DEFAULT_GAMMA]; renderEditableGrids(); render();});
$('r32-gamma-uniform').addEventListener('click',()=>{state.gamma=[1,1,1,1,1,1]; renderEditableGrids(); render();});
$('r32-replan-preview').addEventListener('click',()=>{
  const add=Number($('r32-replenishment').value)||0;
  const next=priorityLabel($('r32-next-priority').value);
  $('r32-replan-note').textContent=`第1回終了後に ${add}箱 を追加補給し、優先基準「${next}」で残りの配送回数について再配分します。`;
});
renderEditableGrids();
render();
})();
