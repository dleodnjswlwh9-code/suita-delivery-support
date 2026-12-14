(()=>{
'use strict';
if(window.__suitaMatlabComparisonInitialized)return;
window.__suitaMatlabComparisonInitialized=true;
const root=document.getElementById('matlab-comparison');
if(!root)return;
const cases=JSON.parse(document.getElementById('mc-data').textContent);
const $=id=>document.getElementById(id);
const DEFAULT_GAMMA=[1,1.7,1,1,1,1.2];
let customCase=null,customSignature='',calculationError='';
let busy=false;
const state={
  targetMode:'fixed',
  fixedTarget:50,
  targets:[50,50,50,50,50,50],
  gamma:[...DEFAULT_GAMMA],
  gammaSettingMode:'byShelter',
  gammaSaved:[...DEFAULT_GAMMA],
  gammaUniform:1,
  delta:0.02,
  sigma:5,
  priority:'time',
  manualPlanId:null,
};
const fmt=(v,d=1)=>Number(v).toLocaleString('ja-JP',{maximumFractionDigits:d,minimumFractionDigits:(d===0?0:0)});
const gammaMode=()=>state.gamma.every(v=>Math.abs(Number(v)-Number(state.gamma[0]))<1e-9)?'uniform':'vary';
const same=(a,b)=>Math.abs(Number(a)-Number(b))<1e-9;
const activeTargets=()=>state.targetMode==='fixed'?Array(6).fill(Number(state.fixedTarget)||0):state.targets.map(v=>Number(v)||0);
const inputSignature=()=>JSON.stringify({gamma:state.gamma.map(Number),targets:activeTargets(),delta:Number(state.delta),sigma:Number(state.sigma)});
const shelterHeader=()=>Array.from({length:6},(_,i)=>`<th>避難所${i+1}</th>`).join('');
function switchButtons(groupId,current,attr='value'){
  const group=$(groupId); if(!group)return;
  group.querySelectorAll(`button[data-${attr}]`).forEach(btn=>{
    const on=String(btn.dataset[attr])===String(current);
    btn.classList.toggle('is-on',on);
    btn.setAttribute('aria-pressed',String(on));
  });
}
const activeCase=()=>{
  if(customCase&&customSignature===inputSignature())return customCase;
  return cases.find(c=>same(c.config.delta,state.delta)&&Number(c.config.sigmaStop)===Number(state.sigma)&&
    Array.isArray(c.config.gamma)&&c.config.gamma.length===state.gamma.length&&
    c.config.gamma.every((v,i)=>same(v,state.gamma[i]))&&
    activeTargets().every(v=>same(v/100,c.config.target)));
};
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
function renderEditableGrids(){
  $('r32-gamma-values').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.gammaSaved.map((v,i)=>`<td><input id="r32-gamma-${i+1}" aria-label="避難所${i+1}の緊急度" type="number" min="1" max="10" step="0.1" value="${v}"></td>`).join('')}</tr></tbody></table>`;
  $('r32-gamma-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.gamma.map(v=>`<td><span class="r32-value-chip">${fmt(v,1)}</span></td>`).join('')}</tr></tbody></table>`;
  $('r32-target-list').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.targets.map((v,i)=>`<td><div class="r32-percent-input"><input id="r32-target-${i+1}" type="number" min="0" max="95" step="1" value="${v}"><span aria-hidden="true">%</span></div></td>`).join('')}</tr></tbody></table>`;
  $('r32-target-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${activeTargets().map(v=>`<td><span class="r32-value-chip">${fmt(v,0)}%</span></td>`).join('')}</tr></tbody></table>`;
  state.gamma.forEach((_,i)=>$('r32-gamma-'+(i+1)).addEventListener('input',()=>{
    state.gammaSaved[i]=Number($('r32-gamma-'+(i+1)).value)||0;
    if(state.gammaSettingMode==='byShelter')state.gamma=[...state.gammaSaved];
    state.manualPlanId=null;
    render();
  }));
  state.targets.forEach((_,i)=>$('r32-target-'+(i+1)).addEventListener('input',()=>{
    state.targets[i]=Number($('r32-target-'+(i+1)).value)||0;
    state.manualPlanId=null;
    render();
  }));
}
function buildScatterPlot(c,picked){
  const plot=$('r32-plot');
  const front=c.result.front||[];
  if(!front.length){plot.innerHTML='';return;}
  const W=960,H=540,L=92,R=44,T=47,B=78;
  plot.setAttribute('viewBox',`0 0 ${W} ${H}`);
  // The archival examples share fixed, comparable axes. If a newly solved
  // custom plan exceeds these limits, expand the range rather than hiding it.
  const xValues=front.map(plan=>Number(plan.f2));
  const yValues=front.map(plan=>Number(plan.f3));
  const minX=Math.min(80, Math.floor((Math.min(...xValues)-5)/25)*25);
  const maxX=Math.max(250, Math.ceil((Math.max(...xValues)+5)/25)*25);
  const minY=Math.min(1.5,Math.floor((Math.min(...yValues)-0.10)*2)/2);
  const maxY=Math.max(4.0,Math.ceil((Math.max(...yValues)+0.10)*2)/2);
  const X=v=>L+(v-minX)/(maxX-minX)*(W-L-R);
  const Y=v=>H-B-(v-minY)/(maxY-minY)*(H-T-B);
  let s=`<rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff"/>`;
  const xTicks=(minX===80&&maxX===250)?[80,100,125,150,175,200,225,250]:Array.from({length:8},(_,i)=>minX+(maxX-minX)*i/7);
  const yTicks=Array.from({length:Math.round((maxY-minY)/0.5)+1},(_,i)=>minY+i*0.5);
  for(const val of xTicks){
    const x=X(val);
    s+=`<line x1="${x}" y1="${T}" x2="${x}" y2="${H-B}" stroke="#cbd2d6" stroke-width="1"/>`;
    s+=`<text x="${x}" y="${H-B+29}" font-size="17" text-anchor="middle" fill="#111111">${fmt(val,0)}</text>`;
  }
  for(const val of yTicks){
    const y=Y(val);
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#cbd2d6" stroke-width="1"/>`;
    s+=`<text x="${L-14}" y="${y+5}" font-size="17" text-anchor="end" fill="#111111">${Number(val).toFixed(1)}</text>`;
  }
  s+=`<line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<line x1="${L}" y1="${T}" x2="${L}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<text x="${(L+W-R)/2}" y="${H-22}" font-size="21" text-anchor="middle" fill="#111111">配送時間 F2（分）</text>`;
  s+=`<text x="25" y="${(T+H-B)/2}" font-size="21" text-anchor="middle" fill="#111111" transform="rotate(-90 25 ${(T+H-B)/2})">途中不足度 F3</text>`;
  const byTime=[...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
  const recommended=state.priority==='time' ? byTime : state.priority==='urgency'
    ? [...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0]
    : [...front].filter(p=>p.f2<=byTime.f2+15+1e-9).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0]||byTime;
  // Place plan labels without covering other plan labels or chart markers.
  // The coordinates below are derived from actual F2/F3 values, never fixed by plan ID.
  const points=front.map(plan=>({plan,cx:X(plan.f2),cy:Y(plan.f3)}));
  const labels=[];
  const labelW=78,labelH=27;
  const candidates=[[-39,-47],[-39,22],[-104,-18],[22,-18],[-104,15],[22,15],[-39,-81],[-39,52]];
  const overlap=(a,b,pad=5)=>a.x<b.x+b.w+pad&&a.x+a.w+pad>b.x&&a.y<b.y+b.h+pad&&a.y+a.h+pad>b.y;
  [...points].sort((a,b)=>b.cx-a.cx).forEach(point=>{
    let best=null,bestPenalty=Infinity;
    for(const [dx,dy] of candidates){
      const x=Math.max(L+2,Math.min(W-R-labelW-2,point.cx+dx));
      const y=Math.max(T+8,Math.min(H-B-labelH-8,point.cy+dy));
      const rect={x,y,w:labelW,h:labelH};
      const overlaps=labels.filter(label=>overlap(rect,label)).length;
      const occluded=points.filter(other=>overlap(rect,{x:other.cx-18,y:other.cy-18,w:36,h:36},2)).length;
      const penalty=overlaps*100+occluded*50+Math.abs(dx+46)*.03+Math.abs(dy+61)*.01;
      if(penalty<bestPenalty){bestPenalty=penalty;best=rect;}
      if(penalty<1)break;
    }
    labels.push({...best,point});
  });
  labels.forEach(({x,y,point})=>{
    const plan=point.plan;
    const selected=plan.id===picked.id;
    const isRecommended=recommended&&plan.id===recommended.id;
    const fill=selected?'#b33d3c':'#4c78d4';
    const stroke=isRecommended?'#5b0f0f':'#203440';
    const r=selected?11:9;
    s+=`<g data-plan="${plan.id}" style="cursor:pointer" role="button" aria-label="計画${plan.id}を表示"><circle cx="${point.cx}" cy="${point.cy}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="2"/><rect x="${x}" y="${y}" width="${labelW}" height="${labelH}" rx="5" fill="#fff" stroke="${selected?'#b33d3c':'#7c8c94'}" stroke-width="1.5"/><text x="${x+labelW/2}" y="${y+19}" font-size="16" text-anchor="middle" font-weight="700" fill="#111111">計画${plan.id}</text></g>`;
  });
  if(recommended)s+=`<text x="${W-R}" y="25" font-size="17" text-anchor="end" fill="#111111" font-weight="700">推奨：計画${recommended.id}</text>`;
  plot.innerHTML=s;
  plot.querySelectorAll('[data-plan]').forEach(node=>node.addEventListener('click',()=>{
    state.manualPlanId=Number(node.getAttribute('data-plan'));
    render();
  }));
}
function roundRoutes(plan,round){return (plan.routes||[]).filter(route=>route.round===round);}
function renderPlanTable(c,picked){
  const front=c.result.front||[];
  $('r32-plan-table').style.setProperty('--plan-count',String(front.length));
  $('r32-plan-table').innerHTML=front.map(plan=>{
    const selected=plan.id===picked.id;
    return `<button type="button" class="r32-choice ${selected?'is-on':''}" aria-pressed="${selected}" data-plan-select="${plan.id}">計画${plan.id}</button>`;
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
  const fastest=[...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
  const urgency=[...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
  const balance=[...front].filter(p=>p.f2<=fastest.f2+15+1e-9).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0] || fastest;
  const recommendedPlan = state.priority==='time' ? fastest : state.priority==='urgency' ? urgency : balance;
  $('r32-reason').textContent = state.manualPlanId && picked.id!==recommendedPlan.id
    ? `手動で計画${picked.id}を選択中です。現在の推奨計画は計画${recommendedPlan.id}です。`
    : state.priority==='time'
      ? '推奨：配送時間が最短の計画を選択'
      : state.priority==='urgency'
        ? '推奨：途中不足度が最小の計画を選択'
        : '推奨：最短＋15分以内で途中不足度が最小の計画を選択';
}
function renderPlanChart(){
  const c=activeCase(); if(!c)return;
  const picked=selectedPlan(c); if(!picked)return;
  const svg=$('r32-bar-chart');
  const demand=c.config.demand || [30,20,10,10,10,10];
  const targets=activeTargets();
  const W=1020,H=500,L=76,R=26,T=28,B=92;
  const chartW=W-L-R, chartH=H-T-B;
  const groupW=chartW/6;
  const barW=Math.min(30, groupW/5.1);
  const gap=barW*0.55;
  const roundPct=[1,2,3].map(round=>{
    const qty=Array(6).fill(0);
    roundRoutes(picked,round).forEach(route=>route.stops.forEach(stop=>{qty[stop.id-1]+=stop.qty;}));
    return qty.map((v,i)=>demand[i]>0?(v/demand[i]*100):0);
  });
  let s=`<rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff" rx="8"/>`;
  [0,25,50,75,100].forEach(v=>{
    const y=T+chartH-(v/100)*chartH;
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#d8dfe3" stroke-width="1"/>`;
    s+=`<text x="${L-10}" y="${y+6}" font-size="17" text-anchor="end" fill="#111111">${v}%</text>`;
  });
  s+=`<line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<line x1="${L}" y1="${T}" x2="${L}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<text x="20" y="${(T+H-B)/2}" font-size="20" text-anchor="middle" fill="#111111" font-weight="700" transform="rotate(-90 20 ${(T+H-B)/2})">配送率（%）</text>`;
  const colors=['#4c78d4','#59a14f','#f2c84b'];
  for(let i=0;i<6;i++){
    const center=L+groupW*(i+0.5);
    const startX=center-(barW*1.5+gap);
    // The target is drawn as one clean line after the bars, not fragmented dashes.
    // Different shelter targets remain distinct and are not interpolated.

    for(let r=0;r<3;r++){
      const value=Math.max(0,Math.min(100,roundPct[r][i]||0));
      const x=startX+r*(barW+gap);
      const h=(value/100)*chartH;
      const y=T+chartH-h;
      s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="${colors[r]}" stroke="#31576b" stroke-width="1" rx="3"/>`;
      s+=`<text x="${x+barW/2}" y="${Math.max(T+16,y-7)}" font-size="14" text-anchor="middle" fill="#111111">${fmt(value,0)}</text>`;
    }
    s+=`<text x="${center}" y="${H-B+32}" font-size="17" text-anchor="middle" fill="#111111" font-weight="700">避難所${i+1}</text>`;
  }
  const goalColor='#b33d3c';
  const goalY=v=>T+chartH-(Math.max(0,Math.min(100,Number(v)||0))/100)*chartH;
  const identicalGoal=targets.every(v=>Math.abs(Number(v)-Number(targets[0]))<1e-9);
  if(identicalGoal){
    // Single, solid target line avoids the broken dotted appearance.
    const y=goalY(targets[0]);
    s+=`<line data-goal="fixed" x1="${L+groupW*0.18}" y1="${y}" x2="${W-R-groupW*0.18}" y2="${y}" stroke="${goalColor}" stroke-width="3.3" stroke-linecap="round"/>`;
  }else{
    // With shelter-specific targets each segment is centered on its own shelter.
    targets.forEach((value,i)=>{
      const cx=L+groupW*(i+0.5), y=goalY(value);
      s+=`<line data-goal="shelter" x1="${cx-groupW*0.36}" y1="${y}" x2="${cx+groupW*0.36}" y2="${y}" stroke="${goalColor}" stroke-width="3.3" stroke-linecap="round"/>`;
    });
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
  const through=Math.max(1,Math.min(3,Number($('r32-replan-round').value)||1));
  const qty=Array(6).fill(0);
  [1,2,3].filter(r=>r<=through).forEach(round=>roundRoutes(picked,round).forEach(route=>route.stops.forEach(stop=>{qty[stop.id-1]+=stop.qty;})));
  const delivered=qty.reduce((a,b)=>a+b,0);
  const remainingNeed=demand.reduce((sum,v,i)=>sum+Math.max(0,v-qty[i]),0);
  const remainingStock=Math.max(0,Number(c.config.stock||40)-delivered);
  $('r32-replan-metrics').innerHTML=[
    [`第${through}回までの配送量`,`${delivered}箱`],
    ['残存在庫',`${remainingStock}箱`],
    ['残り必要量',`${remainingNeed}箱`],
    ['再配分の配送回数',through===3?'追加1回（第4回）':`${3-through}回`],
  ].map(([label,value])=>`<div><span>${label}</span><strong>${value}</strong></div>`).join('');
  if(!$('r32-replan-result').hidden) { /* keep latest result while browsing */ }
}
function render(){
  switchButtons('r32-target-mode',state.targetMode,'mode');
  switchButtons('r32-gamma-mode',state.gammaSettingMode,'mode');
  switchButtons('r32-delta',state.delta);
  switchButtons('r32-priority',state.priority);
  $('r32-target-fixed-wrap').hidden=state.targetMode!=='fixed';
  $('r32-target-preview').hidden=state.targetMode!=='fixed';
  $('r32-target-list').hidden=state.targetMode!=='byShelter';
  $('r32-gamma-fixed-wrap').hidden=state.gammaSettingMode!=='uniform';
  $('r32-gamma-preview').hidden=state.gammaSettingMode!=='uniform';
  $('r32-gamma-values').hidden=state.gammaSettingMode!=='byShelter';
  if(document.activeElement!==$('r32-gamma-fixed'))$('r32-gamma-fixed').value=String(state.gammaUniform);
  if(state.gammaSettingMode==='uniform')$('r32-gamma-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.gamma.map(v=>`<td><span class="r32-value-chip">${fmt(v,1)}</span></td>`).join('')}</tr></tbody></table>`;
  // keep the fixed-mode preview synchronized.
  $('r32-target-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${activeTargets().map(v=>`<td><span class="r32-value-chip">${fmt(v,0)}%</span></td>`).join('')}</tr></tbody></table>`;
  const c=activeCase();
  document.querySelectorAll('[data-r32-result]').forEach(node=>{node.hidden=!c;});
  const hint=$('r32-calc-message');
  $('r32-recalculate').hidden=false;
  hint.textContent=busy?'計算中…':calculationError||(c?(c===customCase?(c.result.fullFront?'新規計算：全非劣目的点を確認':'新規計算：時間内の候補（全非劣解は未証明）'):'Rev32の保存済み参照結果'):'変更した条件は未計算です');
  if(!c)return;
  const picked=selectedPlan(c);
  if(!picked)return;
  renderPicked(c,picked);
  buildScatterPlot(c,picked);
  renderPlanTable(c,picked);
  renderPlanChart();
  renderReplan(c,picked);
  // Legacy detailed route dump removed by operator request.
}
async function recalculate(){
  if(busy)return;
  const targets=activeTargets();
  if(targets.some(v=>!Number.isFinite(v)||v<0||v>95)||state.gamma.some(v=>!Number.isFinite(v)||v<1||v>10)){
    $('r32-calc-message').textContent='目標配分率と緊急度の入力値を確認してください';return;
  }
  const signature=inputSignature();
  const body={gamma:state.gamma,targets,delta:state.delta,sigma:state.sigma,seconds:Number($('r32-calc-seconds').value)};
  calculationError='';busy=true;$('r32-recalculate').disabled=true;render();
  try{
    const response=await fetch('/api/rev32-example-recalculate',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    const res=await response.json();
    if(!response.ok||!res.jobId)throw Error(res.error||'計算を開始できませんでした');
    let result=null;
    for(let iteration=0;iteration<Math.ceil((body.seconds+45)/1.15);iteration++){
      await new Promise(done=>setTimeout(done,1150));
      const polled=await fetch('/api/p2-job/'+encodeURIComponent(res.jobId));
      const job=await polled.json();
      if(!polled.ok)throw Error(job.error||'計算結果を取得できませんでした');
      if(job.status==='error')throw Error(job.error||'配送計画の計算が終了しました');
      if(job.status==='done'){result=job.result;break;}
    }
    if(!result)throw Error('計算結果の取得時間を超過しました');
    if(inputSignature()!==signature){$('r32-calc-message').textContent='条件が変更されました もう一度計算してください';return;}
    customCase={config:{gamma:body.gamma,demand:[30,20,10,10,10,10],stock:40,target:body.targets[0]/100,
        delta:body.delta,sigmaStop:body.sigma},result};
    customSignature=signature;
    state.manualPlanId=null;
  }catch(err){calculationError=err.message||'再計算に失敗しました';}
  finally{busy=false;$('r32-recalculate').disabled=false;render();}
}
$('r32-recalculate').addEventListener('click',recalculate);
$('r32-target-mode').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-mode]'); if(!btn)return;
  state.targetMode=btn.dataset.mode;
  state.manualPlanId=null;
  render();
});
$('r32-target-fixed').addEventListener('input',()=>{state.fixedTarget=Number($('r32-target-fixed').value)||0;state.manualPlanId=null;render();});
$('r32-delta').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  state.delta=Number(btn.dataset.value); state.manualPlanId=null; render();
});
$('r32-priority').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  state.priority=btn.dataset.value; state.manualPlanId=null; render();
});
$('r32-gamma-mode').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-mode]');if(!btn)return;
  if(btn.dataset.mode===state.gammaSettingMode)return;
  state.gammaSettingMode=btn.dataset.mode;
  state.gamma=state.gammaSettingMode==='uniform'?Array(6).fill(state.gammaUniform):[...state.gammaSaved];
  state.manualPlanId=null;
  renderEditableGrids();render();
});
$('r32-gamma-fixed').addEventListener('input',()=>{
  state.gammaUniform=Number($('r32-gamma-fixed').value)||0;
  if(state.gammaSettingMode==='uniform')state.gamma=Array(6).fill(state.gammaUniform);
  state.manualPlanId=null;render();
});

$('r32-replan-round').addEventListener('change',()=>{const c=activeCase();if(c)renderReplan(c,selectedPlan(c));});
// Actual server-side re-optimization: freeze the selected planned rounds, then
// solve the remainder with new stock; do not label an uncomputed preview a plan.
const replanButton=$('r32-replan-preview');
function clearReplan(){
  $('r32-replan-result').hidden=true;
  $('r32-replan-note').textContent='';
}
async function executeReplan(){
  if(replanButton.disabled)return;
  const c=activeCase(); if(!c){$('r32-replan-note').textContent='元の配送計画を計算してください';return;}
  const picked=selectedPlan(c);if(!picked)return;
  const through=Number($('r32-replan-round').value)||1;
  const add=Number($('r32-replenishment').value);
  const priority=$('r32-next-priority').value;
  if(!Number.isInteger(add)||add<0||add>1000){$('r32-replan-note').textContent='追加補給量を0～1000箱の整数で入力してください';return;}
  const delivered=Array(6).fill(0);
  for(let round=1;round<=through;round++){
    roundRoutes(picked,round).forEach(rt=>rt.stops.forEach(stop=>{
      delivered[Number(stop.id)-1]+=Number(stop.qty);
    }));
  }
  const previous=delivered.reduce((a,b)=>a+b,0);
  if(previous>40||delivered.some((v,i)=>v>(c.config.demand||[30,20,10,10,10,10])[i])){
    $('r32-replan-note').textContent='元の配送計画に不整合があります';return;
  }
  const signature=inputSignature()+':'+picked.id+':'+through+':'+add+':'+priority;
  const body={gamma:state.gamma.map(Number),targets:activeTargets(),delta:state.delta,
    throughRound:through,replenishment:add,received:delivered,priority};
  clearReplan();
  replanButton.disabled=true;
  $('r32-replan-note').textContent='追加補給後の残りの配送計画を計算中…';
  try {
    const started=await fetch('/api/rev32-example-replan',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    const queued=await started.json();
    if(!started.ok||!queued.jobId)throw Error(queued.error||'計算を開始できませんでした');
    let result=null;
    for(let i=0;i<85;i++){
      await new Promise(done=>setTimeout(done,950));
      const polled=await fetch('/api/p2-job/'+encodeURIComponent(queued.jobId));
      const job=await polled.json();
      if(!polled.ok||job.status==='error')throw Error(job.error||'再配分計算に失敗しました');
      if(job.status==='done'){result=job.result;break;}
    }
    if(!result?.plan)throw Error('計算結果が得られませんでした');
    const unchanged=inputSignature()+':'+selectedPlan(activeCase()).id+':'+$('r32-replan-round').value+':'+$('r32-replenishment').value+':'+$('r32-next-priority').value;
    if(unchanged!==signature){$('r32-replan-note').textContent='計算中に条件が変更されました もう一度実行してください';return;}
    const plan=result.plan, meta=result.meta;
    $('r32-replan-summary').textContent=`第${meta.startRound}回から${meta.remainingRounds}回 ｜ 追加補給 ${meta.replenishment}箱 ｜ 既配送 ${meta.beforeDelivered}箱 ｜ 今回の配送 ${plan.total}箱 ｜ 所要時間 ${fmt(plan.f2)}分`;
    $('r32-replan-rows').innerHTML=delivered.map((already,i)=>{
      const added=Number(plan.allocation[i])||0;
      return `<tr><td>避難所${i+1}</td><td>${already}</td><td>${added}</td><td>${already+added}</td></tr>`;
    }).join('');
    $('r32-replan-routes').innerHTML=(plan.routes||[]).map(rt=>`<tr><td>第${rt.round}回</td><td>${rt.truck}号車</td><td>${rt.total}箱</td><td>${fmt(rt.minutes)}分</td><td>${rt.stops.map(stop=>`避難所${stop.id}：${stop.qty}箱`).join(' / ')}</td></tr>`).join('') || '<tr><td colspan="5">追加配送なし</td></tr>';
    $('r32-replan-result').hidden=false;
    // Results are already visible in the detailed table; avoid a redundant success sentence.
    $('r32-replan-note').textContent='';
  } catch(error){
    $('r32-replan-result').hidden=true;
    $('r32-replan-note').textContent=`再配分の計算未完了：${error.message||'計算エラー'}`;
  } finally {replanButton.disabled=false;}
}
replanButton.addEventListener('click',executeReplan);
['r32-replenishment','r32-next-priority','r32-replan-round'].forEach(id=>$(id).addEventListener('change',clearReplan));
// If base conditions or a candidate change, hide all previous replan output.
$('r32-priority').addEventListener('click',clearReplan);
$('r32-delta').addEventListener('click',clearReplan);
$('r32-target-mode').addEventListener('click',clearReplan);
$('r32-gamma-mode').addEventListener('click',clearReplan);
$('r32-target-fixed').addEventListener('input',clearReplan);
$('r32-gamma-fixed').addEventListener('input',clearReplan);
$('r32-plan-table').addEventListener('click',clearReplan);
$('r32-plot').addEventListener('click',clearReplan);
$('r32-gamma-values').addEventListener('input',clearReplan);
$('r32-target-list').addEventListener('input',clearReplan);

renderEditableGrids();
render();
})();
