(()=>{
'use strict';
if(window.__suitaMatlabComparisonInitialized)return;
window.__suitaMatlabComparisonInitialized=true;
const root=document.getElementById('matlab-comparison');
if(!root)return;
const $=id=>document.getElementById(id);
const DEFAULT_GAMMA=[1,1.7,1,1,1,1.2];
const DEFAULT_REPLENISHMENT=3, DEFAULT_ADDITIONAL_VEHICLES=1;
let customCase=null,customSignature='',calculationError='';
let busy=false,replanBusy=false;
let clientId;try{clientId=sessionStorage.getItem('suitaExampleClientId');if(!clientId){clientId=globalThis.crypto?.randomUUID?.()||Array.from(globalThis.crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('');sessionStorage.setItem('suitaExampleClientId',clientId);}}catch(e){clientId=Date.now().toString(36)+Math.random().toString(36).slice(2)+Math.random().toString(36).slice(2);}
const jobs={initial:null,rolling:null};
const cancelButton=kind=>$(kind==='initial'?'r38-cancel-initial':'r38-cancel-rolling');
function setJob(kind,id){jobs[kind]=id;cancelButton(kind).hidden=!id;cancelButton(kind).disabled=false;}
function statusText(job){const n=Number(job.elapsedSeconds)||0;return job.cancelRequested?'計算を中止しています…':`計算中…（${Math.floor(n/60)}分${n%60}秒）`;}
async function runJob(path,body,kind,report){
  const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...body,clientId})});
  const info=await response.json();
  if(!response.ok||!info.jobId){if(info.activeJobId)setJob(kind,info.activeJobId);throw Error(info.error||'計算を開始できませんでした');}
  setJob(kind,info.status==='done'?null:info.jobId);
  while(true){
    const res=await fetch('/api/p2-job/'+encodeURIComponent(info.jobId),{cache:'no-store'}),job=await res.json();
    if(!res.ok||job.status==='error'){setJob(kind,null);throw Error(job.error||'計算に失敗しました');}
    if(job.status==='cancelled'){setJob(kind,null);throw Error('計算を中止しました');}
    if(job.status==='done'){setJob(kind,null);return job.result;}
    if(job.status!=='working'){setJob(kind,null);throw Error('計算状態を確認できません');}
    report(statusText(job));await new Promise(done=>setTimeout(done,800));
  }
}
async function cancelJob(kind){
  const id=jobs[kind];if(!id)return;const button=cancelButton(kind),note=$(kind==='initial'?'r32-calc-message':'r32-replan-note');button.disabled=true;
  try{
    const r=await fetch('/api/example-job/'+encodeURIComponent(id)+'/cancel',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({clientId})});const j=await r.json();if(!r.ok)throw Error(j.error||'中止できませんでした');
    note.textContent='計算を中止しています…';
    while(true){const rr=await fetch('/api/p2-job/'+encodeURIComponent(id),{cache:'no-store'}),p=await rr.json();if(!rr.ok||p.status!=='working')break;await new Promise(done=>setTimeout(done,400));}
    setJob(kind,null);note.textContent='前の計算を終了しました 再計算できます';
  }catch(e){note.textContent=e.message;button.disabled=false;}
}
for(const kind of ['initial','rolling'])cancelButton(kind).addEventListener('click',()=>cancelJob(kind));
let confirmed=[], rollingResult=null, rollingPicked=null, rollingInput=null, settling=false, endedByObservation=false, resumeEarly=false;
const DEFAULT_DEMAND=[30,20,10,10,10,10];
const DEFAULT_INITIAL_STOCK=Array(6).fill(0);
const XY=[[0,0],[2,1],[5,1],[1,4],[6,4],[2,7],[7,7]];
const DEFAULT_TRAVEL=XY.map(([x,y])=>XY.map(([u,v])=>2*(Math.abs(x-u)+Math.abs(y-v))));
let policy=null;
const parseList=text=>text.split(/[,、\s]+/).filter(Boolean).map(Number);
const numberValue=id=>{const value=$(id).value;return String(value).trim()===''?NaN:Number(value);};
const observationFields=['demand','targets','gamma'];
const observationIds=()=>[...observationFields.flatMap(key=>Array.from({length:6},(_,i)=>`r46-ob-${key}-${i}`)),...Array.from({length:49},(_,i)=>`r46-road-${Math.floor(i/7)}-${i%7}`),'r46-rolling-delta','r46-rolling-keep'];
function invalidateRolling(){
  if(rollingPicked&&!replanBusy){rollingPicked=null;rollingResult=null;rollingInput=null;$('r32-replan-result').hidden=true;$('r32-replan-note').textContent='';}
  
  renderReplan();
}
function renderRoadInputs(matrix){
  const names=['拠点',...Array.from({length:6},(_,i)=>`避難所${i+1}`)];
  $('r46-travel-table').innerHTML=`<table class="r32-edit-table r46-travel-table"><thead><tr><th>出発 → 到着</th>${names.map(n=>`<th>${n}</th>`).join('')}</tr></thead><tbody>${matrix.map((row,i)=>`<tr><th>${names[i]}</th>${row.map((v,j)=>`<td><input id="r46-road-${i}-${j}" aria-label="${names[i]}から${names[j]}への移動時間（分）" type="number" min="0" max="10000" step="any" value="${v}" ${i===j?'readonly':''}></td>`).join('')}</tr>`).join('')}</tbody></table>`;
  for(let i=0;i<7;i++)for(let j=0;j<7;j++)$(`r46-road-${i}-${j}`).addEventListener('input',invalidateRolling);
}
function setObservation(p){
  const fields=[['demand','必要量（箱）',1,10000,1],['targets','目標配分率（%）',0,99.999999999,'any'],['gamma','緊急度',1,10,.1]];
  $('r46-observation-table').innerHTML=`<table class="r32-edit-table r46-observation-table"><thead><tr><th>項目</th>${shelterHeader()}</tr></thead><tbody>${fields.map(([key,label,min,max,step])=>`<tr><th>${label}</th>${p[key].map((v,i)=>`<td><input id="r46-ob-${key}-${i}" type="number" aria-label="避難所${i+1} ${label}" min="${min}" max="${max}" step="${step}" value="${Number(v.toFixed(10))}"></td>`).join('')}</tr>`).join('')}</tbody></table>`;
  observationFields.forEach(key=>p[key].forEach((_,i)=>$(`r46-ob-${key}-${i}`).addEventListener('input',invalidateRolling)));
  renderRoadInputs(p.travel);
  $('r46-rolling-delta').value=String(Number((100*p.delta).toFixed(10)));
  $('r46-rolling-keep').value=p.keep?'yes':'no';
  $('r39-observe').open=false;$('r46-road-details').open=false;
  
}
function currentObservation(){
  const values=Object.fromEntries(observationFields.map(key=>[key,Array.from({length:6},(_,i)=>numberValue(`r46-ob-${key}-${i}`))]));
  return {...values,travel:Array.from({length:7},(_,i)=>Array.from({length:7},(_,j)=>numberValue(`r46-road-${i}-${j}`))),
    initialStock:[...policy.initialStock],depotStock:policy.depotStock,initialFleet:policy.initialFleet,capacity:policy.capacity,
    delta:numberValue('r46-rolling-delta')/100,keep:$('r46-rolling-keep').value==='yes',adoptAspiration:false};
}

async function post(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(data.error||'入力を確認してください');return data;}
const reasonLabels={horizon:'配送回数上限',stock_exhausted:'在庫不足',no_active:'追加配送対象なし',no_vehicle:'車両不足',required_visits_infeasible:'必須訪問条件を満たせない'};
function showSummary(summary){const el=$('r39-ex-post');el.hidden=false;el.textContent=`${summary.stopReason?'実績評価':'現時点で終了した場合の実績評価'} ｜ 累積所要時間 ${fmt(summary.F2ex)}分 ｜ 早期供給指標 ${fmt(summary.F3ex,4)} ｜ 残庫 ${summary.endStock}箱 ｜ 目標未達 ${summary.belowAspiration.length}か所${summary.stopReason?' ｜ 停止理由：'+reasonLabels[summary.stopReason]:''}`;}
async function refreshSummary(){if(!policy||!confirmed.length)return;try{const summary=await post('/api/example-ex-post',{history:confirmed,demand:policy.demand,initialStock:policy.initialStock,targets:policy.targets.map(x=>x/100),gamma:policy.gamma,stock:stockBefore(),fleet:fleetBefore(),capacity:policy.capacity});if(summary.stopReason||confirmed.length===3)showSummary(summary);else $('r39-ex-post').hidden=true;}catch(e){$('r39-ex-post').hidden=false;$('r39-ex-post').textContent=e.message;}}
function priorityPick(front,priority){
 const fast=[...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
 if(priority==='time')return fast;if(priority==='urgency')return [...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
 return [...front].filter(p=>p.f2<=fast.f2+15+1e-9).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0]||fast;
}
async function settlePlan(plan,round,observed,stock,fleet){
 const routes=roundRoutes(plan,round),qty=roundQuantities(plan,round);
 const orders=Array.from({length:fleet},(_,i)=>routes.find(rt=>Number(rt.truck)===i+1)?.stops.map(st=>Number(st.id))||[]);
 const result=await post('/api/example-settle',{stock,fleet,capacity:observed.capacity,demand:observed.demand,travel:observed.travel,received:securedQty(observed.initialStock),qty,orders,minutes:null});
 if(!same(result.minutes,Math.max(0,...routes.map(rt=>Number(rt.minutes)))))throw Error('経路と所要時間が一致しません');
 return {...result,round,planId:plan.id,routes:JSON.parse(JSON.stringify(routes))};
}
const totalQty=qty=>qty.reduce((a,b)=>a+b,0);
const confirmedQty=()=>Array.from({length:6},(_,i)=>confirmed.reduce((a,r)=>a+r.qty[i],0));
const securedQty=(initial=policy?.initialStock||state.initialStock)=>confirmedQty().map((q,i)=>q+initial[i]);
const fullySupplied=()=>!!policy&&confirmed.length>0&&securedQty().every((q,i)=>q>=policy.demand[i]);
const deliveryDone=()=>confirmed.length===3||(fullySupplied()&&!resumeEarly)||endedByObservation;
const stockBefore=()=>(policy?.depotStock??state.depotStock)+confirmed.reduce((a,r)=>a+(r.replenishment||0)-totalQty(r.qty),0);
const fleetBefore=()=>(policy?.initialFleet??state.initialFleet)+confirmed.reduce((a,r)=>a+(r.additionalVehicles||0),0);
const state={
  demand:[...DEFAULT_DEMAND],initialStock:[...DEFAULT_INITIAL_STOCK],depotStock:36,initialFleet:4,capacity:8,keep:true,adoptAspiration:false,
  targetMode:'fixed',
  fixedTarget:60,
  targets:[60,60,60,60,60,60],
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
const inputSignature=()=>JSON.stringify({demand:state.demand,initialStock:state.initialStock,gamma:state.gamma.map(Number),targets:activeTargets(),delta:Number(state.delta),sigma:Number(state.sigma),depotStock:state.depotStock,initialFleet:state.initialFleet,capacity:state.capacity,keep:state.keep,adoptAspiration:state.adoptAspiration});
const shelterHeader=()=>Array.from({length:6},(_,i)=>`<th>避難所${i+1}</th>`).join('');
function switchButtons(groupId,current,attr='value'){
  const group=$(groupId); if(!group)return;
  group.querySelectorAll(`button[data-${attr}]`).forEach(btn=>{
    const on=String(btn.dataset[attr])===String(current);
    btn.classList.toggle('is-on',on);
    btn.setAttribute('aria-pressed',String(on));
  });
}
// Only a completed operator-requested calculation may populate the screen.
const activeCase=()=>!busy&&customCase&&customSignature===inputSignature()?customCase:null;
function invalidateInitial(){
  customCase=null;customSignature='';calculationError='';state.manualPlanId=null;
  $('r37-initial-lock').textContent='';
}
function resetReplenishment(){
  $('r32-replenishment').value=String(DEFAULT_REPLENISHMENT);
  $('r37-add-vehicles').value=String(Math.min(DEFAULT_ADDITIONAL_VEHICLES,Math.max(0,10-fleetBefore())));
}
const selectedPlan=(c)=>{
  const front=c.result.front||[];
  if(!front.length)return null;
  const recommended=priorityPick(front,state.priority);
  return front.find(p=>p.id===state.manualPlanId) || recommended;
};
const priorityLabel=value=>({time:'配送時間優先',urgency:'早期供給優先',balance:'時間・早期供給の両立'}[value]||value);
function renderSupplyInputs(){
  $('r44-supply-inputs').innerHTML=`<table class="r32-edit-table"><thead><tr><th scope="col">項目</th>${shelterHeader()}<th scope="col">合計</th></tr></thead><tbody>
    <tr><th scope="row">必要量（箱）</th>${state.demand.map((v,i)=>`<td><input id="r44-demand-${i+1}" aria-label="避難所${i+1}の必要量（箱）" type="number" min="1" max="10000" step="1" value="${v}"></td>`).join('')}<td id="r44-demand-total" class="r44-total"></td></tr>
    <tr><th scope="row">初期備蓄量（箱）</th>${state.initialStock.map((v,i)=>`<td><input id="r44-stock-${i+1}" aria-label="避難所${i+1}の初期備蓄量（箱）" type="number" min="0" max="10000" step="1" value="${v}"></td>`).join('')}<td id="r44-stock-total" class="r44-total"></td></tr>
    <tr class="r44-residual"><th scope="row">残余需要（箱）</th>${state.demand.map((v,i)=>`<td id="r44-residual-${i+1}"></td>`).join('')}<td id="r44-residual-total" class="r44-total"></td></tr></tbody></table>`;
  for(const [field,prefix] of [['demand','r44-demand-'],['initialStock','r44-stock-']]){
    state[field].forEach((_,i)=>$(prefix+(i+1)).addEventListener('input',()=>{
      if(busy||settling||confirmed.length)return;
      const value=$(prefix+(i+1)).value;
      state[field][i]=value.trim()===''?NaN:Number(value);
      invalidateInitial();render();
    }));
  }
}
const validQuantity=(v,min)=>Number.isInteger(v)&&v>=min&&v<=10000;
function renderSupplyTotals(){
  const d=state.demand,s=state.initialStock;
  const residual=d.map((v,i)=>validQuantity(v,1)&&validQuantity(s[i],0)?Math.max(0,v-s[i]):NaN);
  for(let i=0;i<6;i++)$('r44-residual-'+(i+1)).textContent=Number.isFinite(residual[i])?fmt(residual[i],0):'—';
  for(const [id,values,min] of [['r44-demand-total',d,1],['r44-stock-total',s,0],['r44-residual-total',residual,0]])$(id).textContent=values.every(v=>validQuantity(v,min))?fmt(totalQty(values),0):'—';
}
function renderEditableGrids(){
  $('r32-gamma-values').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.gammaSaved.map((v,i)=>`<td><input id="r32-gamma-${i+1}" aria-label="避難所${i+1}の緊急度" type="number" min="1" max="10" step="0.1" value="${v}"></td>`).join('')}</tr></tbody></table>`;
  $('r32-gamma-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.gamma.map(v=>`<td><span class="r32-value-chip">${fmt(v,1)}</span></td>`).join('')}</tr></tbody></table>`;
  $('r32-target-list').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${state.targets.map((v,i)=>`<td><div class="r32-percent-input"><input id="r32-target-${i+1}" type="number" min="0" max="95" step="1" value="${v}"><span aria-hidden="true">%</span></div></td>`).join('')}</tr></tbody></table>`;
  $('r32-target-preview').innerHTML=`<table class="r32-edit-table"><thead><tr>${shelterHeader()}</tr></thead><tbody><tr>${activeTargets().map(v=>`<td><span class="r32-value-chip">${fmt(v,0)}%</span></td>`).join('')}</tr></tbody></table>`;
  state.gamma.forEach((_,i)=>$('r32-gamma-'+(i+1)).addEventListener('input',()=>{
    state.gammaSaved[i]=Number($('r32-gamma-'+(i+1)).value)||0;
    if(state.gammaSettingMode==='byShelter')state.gamma=[...state.gammaSaved];
    invalidateInitial();
    render();
  }));
  state.targets.forEach((_,i)=>$('r32-target-'+(i+1)).addEventListener('input',()=>{
    state.targets[i]=Number($('r32-target-'+(i+1)).value)||0;
    invalidateInitial();
    render();
  }));
}
function buildScatterPlot(c,picked,plotId='r32-plot',priority=state.priority,onPick=null){
  const plot=$(plotId);
  const front=c.result.front||[];
  if(!front.length){plot.innerHTML='';return;}
  const W=960,H=540,L=122,R=44,T=47,B=78;
  plot.setAttribute('viewBox',`0 0 ${W} ${H}`);
  // Scale each axis to the actual nondominated objective range.
  function scale(values,minSpan){
    const low=Math.min(...values), high=Math.max(...values),span=Math.max(high-low, minSpan, Math.abs(high)*1e-12);
    const pad=span*.14, center=(low+high)/2, lower=Math.max(0,center-span/2-pad),upper=center+span/2+pad;
    const raw=(upper-lower)/5, power=10**Math.floor(Math.log10(raw));
    const step=[1,2,2.5,5,10].map(k=>k*power).find(k=>k>=raw);
    const lo=Math.max(0,Math.floor(lower/step+1e-10)*step),hi=Math.ceil(upper/step-1e-10)*step;
    return {lo,hi,ticks:Array.from({length:Math.round((hi-lo)/step)+1},(_,i)=>lo+i*step),digits:Math.min(10,Math.max(0,-Math.floor(Math.log10(step))+(Math.abs(step/power-2.5)<1e-8?1:0)))};
  }
  const sx=scale(front.map(p=>Number(p.f2)),.5),sy=scale(front.map(p=>Number(p.f3)),.0001);
  const X=v=>L+(v-sx.lo)/(sx.hi-sx.lo)*(W-L-R);
  const Y=v=>H-B-(v-sy.lo)/(sy.hi-sy.lo)*(H-T-B);
  let s=`<rect x="0" y="0" width="${W}" height="${H}" fill="#ffffff"/>`;
  const xTicks=sx.ticks,yTicks=sy.ticks;
  for(const val of xTicks){
    const x=X(val);
    s+=`<line x1="${x}" y1="${T}" x2="${x}" y2="${H-B}" stroke="#cbd2d6" stroke-width="1"/>`;
    s+=`<text x="${x}" y="${H-B+29}" font-size="17" text-anchor="middle" fill="#111111">${Number(val).toFixed(sx.digits)}</text>`;
  }
  for(const val of yTicks){
    const y=Y(val);
    s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#cbd2d6" stroke-width="1"/>`;
    s+=`<text x="${L-14}" y="${y+5}" font-size="17" text-anchor="end" fill="#111111">${Number(val).toFixed(sy.digits)}</text>`;
  }
  s+=`<line x1="${L}" y1="${H-B}" x2="${W-R}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<line x1="${L}" y1="${T}" x2="${L}" y2="${H-B}" stroke="#202a30" stroke-width="2"/>`;
  s+=`<text x="${(L+W-R)/2}" y="${H-22}" font-size="21" text-anchor="middle" fill="#111111">配送時間 F2（分）</text>`;
  s+=`<text x="25" y="${(T+H-B)/2}" font-size="21" text-anchor="middle" fill="#111111" transform="rotate(-90 25 ${(T+H-B)/2})">途中不足度 F3</text>`;
  const recommended=priorityPick(front,priority);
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
    s+=`<g data-plan="${plan.id}" style="cursor:pointer" role="button" tabindex="0" aria-label="計画${plan.id}を表示"><circle cx="${point.cx}" cy="${point.cy}" r="${r}" fill="${fill}" stroke="${stroke}" stroke-width="2"/><rect x="${x}" y="${y}" width="${labelW}" height="${labelH}" rx="5" fill="#fff" stroke="${selected?'#b33d3c':'#7c8c94'}" stroke-width="1.5"/><text x="${x+labelW/2}" y="${y+19}" font-size="16" text-anchor="middle" font-weight="700" fill="#111111">計画${plan.id}</text></g>`;
  });
  if(recommended)s+=`<text x="${W-R}" y="25" font-size="17" text-anchor="end" fill="#111111" font-weight="700">推奨：計画${recommended.id}</text>`;
  plot.innerHTML=s;
  plot.querySelectorAll('[data-plan]').forEach(node=>{
    const choose=()=>{
      const id=Number(node.getAttribute('data-plan'));
      const plan=front.find(p=>Number(p.id)===id); if(!plan)return;
      if(onPick)onPick(plan);else{if(confirmed.length)return;state.manualPlanId=plan.id;clearReplan();render();}
      showPlanPopup(plotId,plan);
    };
    node.addEventListener('click',choose);
    node.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();choose();}});
  });
}
function roundRoutes(plan,round){return (plan.routes||[]).filter(route=>Number(route.round)===Number(round)&&Number(route.total)>0);}
function usedRounds(plan){return [...new Set((plan.routes||[]).filter(rt=>Number(rt.total)>0).map(rt=>Number(rt.round)))].sort((a,b)=>a-b);}
function showPlanPopup(plotId,plan){
  const plot=$(plotId),popup=$(plotId+'-popup'),wrap=popup.parentElement;
  const mark=plot.querySelector(`[data-plan="${plan.id}"] circle`);
  if(!mark)return;
  popup.innerHTML=`<button type="button" aria-label="閉じる">×</button><strong>計画${plan.id}</strong><br>配送時間：${fmt(plan.f2)}分<br>配送回数：${usedRounds(plan).length}回<br>総配送量：${fmt(plan.total,0)}箱<br>途中不足度：${fmt(plan.f3,3)}`;
  popup.hidden=false;popup.querySelector('button').onclick=()=>{popup.hidden=true;};
  const a=mark.getBoundingClientRect(),b=wrap.getBoundingClientRect();
  popup.style.left=Math.max(8,Math.min(a.left-b.left+a.width+8,b.width-popup.offsetWidth-8))+'px';
  popup.style.top=Math.max(0,a.top-b.top-popup.offsetHeight-8)+'px';
}
document.addEventListener('keydown',e=>{if(e.key==='Escape')document.querySelectorAll('.r36-popup').forEach(el=>el.hidden=true);});
function roundQuantities(plan,round){const qty=Array(6).fill(0);roundRoutes(plan,round).forEach(rt=>rt.stops.forEach(stop=>qty[Number(stop.id)-1]+=Number(stop.qty)));return qty;}
function renderDeliveryBars(svgId,legendId,plan,demand,targets,fixed=[],currentRound=null,initial=state.initialStock){
  const svg=$(svgId), colors=['#4c78d4','#59a14f','#f2c84b'];
  const fixedRounds=new Set(fixed.map(r=>r.round));
  const series=[...fixed.map(r=>({round:r.round,qty:r.qty,fixed:true})),...usedRounds(plan).filter(r=>!fixedRounds.has(r)).map(r=>({round:r,qty:roundQuantities(plan,r),fixed:false}))].sort((a,b)=>a.round-b.round);
  series.forEach(v=>{v.color=colors[(v.round-1)%colors.length];v.label=`第${v.round}回${v.fixed?'（確定）':v.round===currentRound?'（今回）':'（予定）'}`;});
  if(initial.some(v=>v>0))series.unshift({qty:initial,color:'#a9b1b7',label:'初期備蓄量',fixed:false});
  $(legendId).innerHTML=series.map(v=>`<span><i style="background:${v.color}"></i>${v.label}</span>`).join('')+(fixed.length?'<span><i class="r37-hatch"></i>確定済み</span>':'')+'<span><i class="r32-target-key"></i>目標配分率</span>';
  const W=1020,H=500,L=86,R=26,T=40,B=78,chartW=W-L-R,chartH=H-T-B,groupW=chartW/6,barW=groupW*.49;const maxPct=Math.max(100,Math.ceil(Math.max(...demand.map((d,i)=>100*series.reduce((a,r)=>a+r.qty[i],0)/d))/25)*25);const ticks=Array.from({length:5},(_,i)=>maxPct*i/4);
  const pattern=svgId+'-fixed';
  let s=`<defs><pattern id="${pattern}" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V9" stroke="#222" stroke-width="2.5"/></pattern></defs><rect width="${W}" height="${H}" fill="#fff"/>`;
  for(const v of ticks){const y=T+chartH-v/maxPct*chartH;s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#d8dfe3"/><text x="${L-10}" y="${y+6}" text-anchor="end" font-size="18">${fmt(v,1)}%</text>`;}
  s+=`<path d="M${L} ${T}V${H-B}H${W-R}" fill="none" stroke="#222" stroke-width="2"/><text x="22" y="${(T+H-B)/2}" text-anchor="middle" font-size="20" transform="rotate(-90 22 ${(T+H-B)/2})">累積供給率（%）</text>`;
  for(let i=0;i<6;i++){
    const center=L+groupW*(i+.5),x=center-barW/2;let cum=0;
    series.forEach(v=>{const q=v.qty[i];if(!q)return;const pct=100*q/demand[i],h=pct/maxPct*chartH;cum+=q;const y=T+chartH-100*cum/demand[i]/maxPct*chartH;
      s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="${v.color}" stroke="#333"><title>避難所${i+1} ${v.label}：${q}箱（累計${cum}箱）</title></rect>`;
      if(v.fixed)s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="url(#${pattern})" pointer-events="none"/>`;
      if(h>=24)s+=`<text x="${center}" y="${y+h/2+6}" font-size="16" text-anchor="middle" fill="#111" stroke="white" stroke-width="3" paint-order="stroke">${q}箱</text>`;
    });
    s+=`<text x="${center}" y="${T+chartH-100*cum/demand[i]/maxPct*chartH-8}" font-size="18" text-anchor="middle">${fmt(100*cum/demand[i],1)}%</text><text x="${center}" y="${H-B+32}" font-size="18" text-anchor="middle">避難所${i+1}</text>`;
  }
  const goalY=v=>T+chartH-Number(v)/maxPct*chartH;
  if(targets.every(v=>same(v,targets[0]))){const y=goalY(targets[0]);s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#b33d3c" stroke-width="3"/>`;}
  else targets.forEach((v,i)=>{const cx=L+groupW*(i+.5),y=goalY(v);s+=`<line x1="${cx-groupW*.4}" y1="${y}" x2="${cx+groupW*.4}" y2="${y}" stroke="#b33d3c" stroke-width="3"/>`;});
  svg.innerHTML=s;
}
const circled=n=>'⓪①②③④⑤⑥'[Number(n)]||String(n);
function destinations(routes){
 const ids=[...new Set(routes.flatMap(rt=>rt.stops.map(st=>Number(st.id))))].sort((a,b)=>a-b);
 return ids.length?'避難所'+ids.map(circled).join('，'):'—';
}
const routeTime=routes=>Math.max(0,...routes.map(rt=>Number(rt.minutes)));
function summaryRows(plan,fixed=[]){
 const rounds=[...new Set([...fixed.map(r=>r.round),...usedRounds(plan)])].sort((a,b)=>a-b);
 return rounds.map(r=>{
  const record=fixed.find(v=>v.round===r),routes=record?.routes||roundRoutes(plan,r);
  return `<tr><td>第${r}回${record?'（確定）':''}</td><td>${routes.length}台</td><td>${fmt(record?.minutes??routeTime(routes))}分</td><td>${destinations(routes)}</td></tr>`;
 }).join('');
}
function renderRouteMaps(id,routes,round,travel,locked=false){
 const el=$(id), modified=travel?.some((row,i)=>row.some((v,j)=>!same(v,DEFAULT_TRAVEL[i][j])));
 const colors=['#176baf','#2f8049','#ac462c','#7551a0','#137c80','#a35a14'];
 const grid=routes.map(rt=>{
  const color=colors[(Number(rt.truck)-1)%colors.length], marker=id+'-'+round+'-'+rt.truck, step=29, X=x=>25+x*step,Y=y=>228-y*step;
  const node=n=>[X(XY[n][0]),Y(XY[n][1])], seq=[0,...rt.stops.map(st=>Number(st.id)),0];
  let svg=`<svg viewBox="0 0 254 254" role="img" aria-label="第${round}回 ${rt.truck}号車の訪問経路"><defs><marker id="${marker}" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path d="M0 0L5 2.5L0 5Z" fill="${color}"/></marker><marker id="${marker}-return" markerWidth="5" markerHeight="5" refX="4" refY="2.5" orient="auto"><path d="M0 0L5 2.5L0 5Z" fill="#b34530"/></marker></defs><rect width="254" height="254" fill="#fff"/>`;
  for(let i=0;i<=7;i++)svg+=`<path d="M${X(i)} ${Y(0)}V${Y(7)} M${X(0)} ${Y(i)}H${X(7)}" fill="none" stroke="#c4cbd0" stroke-width="1"/>`;
  for(let i=1;i<seq.length;i++){
   const a=node(seq[i-1]),b=node(seq[i]),back=i===seq.length-1,mid=back?[a[0],b[1]]:[b[0],a[1]];
   const pts=[a,mid,b].filter((p,j,arr)=>!j||p[0]!==arr[j-1][0]||p[1]!==arr[j-1][1]);
   svg+=`<polyline points="${pts.map(p=>p.join(',')).join(' ')}" fill="none" stroke="${back?'#b34530':color}" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" ${back?'stroke-dasharray="6 4"':''}/>`;
   for(let j=1;j<pts.length;j++){
    const [x,y]=pts[j-1], [u,v]=pts[j],dx=u-x,dy=v-y,d=Math.hypot(dx,dy);
    if(d>0)svg+=`<line x1="${x+dx*.28}" y1="${y+dy*.28}" x2="${x+dx*.62}" y2="${y+dy*.62}" stroke="${back?'#b34530':color}" stroke-width="3" marker-end="url(#${marker}${back?'-return':''})"/>`;
   }
  }
  XY.forEach((_,n)=>{const [x,y]=node(n),visit=seq.includes(n);svg+=`<circle cx="${x}" cy="${y}" r="${n?11:13}" fill="${n===0?'#f4cc58':visit?'#fff':'#edf0f2'}" stroke="${visit?color:'#a8b1b6'}" stroke-width="${visit?2.6:1}"/><text x="${x}" y="${y+4}" text-anchor="middle" font-size="${n===0?10:13}" font-weight="700" fill="#111">${n||'拠点'}</text>`;});
  svg+='</svg>';
  return `<figure><figcaption><span>${rt.truck}号車</span><span>${fmt(rt.minutes,3)}分</span></figcaption>${svg}<div class="r47-route-sequence">${seq.map(n=>n===0?'拠点':circled(n)).join(' → ')}</div></figure>`;
 }).join('');
 el.innerHTML=`<section class="r47-route-section"><div class="r47-route-header"><h3>第${round}回の輸送経路${locked?'（確定）':''}</h3><strong>配送完了時間：${fmt(routeTime(routes),3)}分</strong></div><div class="r47-route-note">${modified?'※ 格子は模式図・所要時間は変更後の移動時間を使用':'※ 格子1区画＝2分'}　実線：往路・訪問間　赤い破線：拠点への帰路</div><div class="r47-route-grid">${grid}</div></section>`;
}
function renderPlanChart(){
  const c=activeCase();if(!c)return;const picked=selectedPlan(c);if(!picked)return;
  const rounds=usedRounds(picked),demand=c.config.demand;
  renderDeliveryBars('r32-bar-chart','r32-bar-legend',picked,demand,c.config.targets,confirmed.slice(0,1),1,c.config.initialStock);
  const total=Number(picked.total)||0;
  $('r32-bars-summary').textContent=`計画${picked.id} ｜ ${rounds.map(r=>`第${r}回 ${roundQuantities(picked,r).reduce((a,b)=>a+b,0)}箱`).join(' ・ ')} ｜ 全配送 ${total}箱`;
  $('r32-round-details').innerHTML=rounds.map(round=>{const routes=roundRoutes(picked,round),qty=routes.reduce((a,v)=>a+Number(v.total),0),names=destinations(routes);return `<tr><td>第${round}回</td><td>${qty}箱</td><td>${routes.length}台</td><td>${fmt(picked.roundTimes[round-1]||0)}分</td><td>${names}</td></tr>`;}).join('')+`<tr><th>全配送</th><th>${total}箱</th><th>延べ${rounds.reduce((a,r)=>a+roundRoutes(picked,r).length,0)}台</th><th>${fmt(picked.f2)}分</th><th>${new Set((picked.routes||[]).flatMap(rt=>rt.stops.map(st=>st.id))).size}か所</th></tr>`;
  renderRouteMaps('r47-route-first',confirmed[0]?.routes||roundRoutes(picked,1),1,confirmed[0]?.travel||DEFAULT_TRAVEL,!!confirmed.length);
}
function compactFinalCharts(){
  const colors=['#a9b1b7','#4c78d4','#59a14f','#f2c84b'], demand=policy.demand, initial=policy.initialStock, targets=policy.targets;
  const maxPct=Math.max(100,Math.ceil(Math.max(...securedQty().map((q,i)=>100*q/demand[i]))/25)*25);
  const W=344,H=268,L=42,R=12,T=24,B=43,plotW=W-L-R,plotH=H-T-B,groupW=plotW/6;
  const Y=p=>T+plotH-p/maxPct*plotH;
  const fmtRate=p=>p>=1000?fmt(p,0):fmt(p,1);
  $('r45-final-legend').innerHTML=(initial.some(q=>q>0)?'<span><i style="background:#a9b1b7"></i>初期備蓄量</span>':'')+confirmed.map(r=>`<span><i style="background:${colors[r.round]}"></i>第${r.round}回</span>`).join('')+'<span><i class="r32-target-key"></i>目標配分率</span>';
  $('r45-final-charts').innerHTML=[1,2,3].map(round=>{
    const history=confirmed.filter(r=>r.round<=round), current=confirmed.find(r=>r.round===round);
    const used=[{qty:initial,color:colors[0],label:'初期備蓄量'},...history.map(r=>({qty:r.qty,color:colors[r.round],label:`第${r.round}回`}))];
    let svg=`<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="第${round}回終了時の累積供給率"><text x="5" y="14" font-size="13">（%）</text>`;
    for(let j=0;j<=4;j++){const v=maxPct*j/4,y=Y(v);svg+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#aeb7bd"/><text x="${L-6}" y="${y+4}" text-anchor="end" font-size="13" fill="#111">${fmt(v,0)}</text>`;}
    svg+=`<path d="M${L} ${T}V${H-B}H${W-R}" stroke="#333" fill="none" stroke-width="1.5"/>`;
    for(let i=0;i<6;i++){
      const cx=L+groupW*(i+.5),bw=groupW*.56,x=cx-bw/2;
      let total=0;
      for(const r of used){const amount=r.qty[i];if(!amount)continue;const prev=total;total+=amount;const top=Y(100*total/demand[i]),height=Y(100*prev/demand[i])-top;svg+=`<rect x="${x}" y="${top}" width="${bw}" height="${height}" fill="${r.color}" stroke="#333" stroke-width=".7"><title>避難所${i+1} ${r.label}：${amount}箱</title></rect>`;}
      const pct=100*total/demand[i];svg+=`<text x="${cx}" y="${Math.max(13,Y(pct)-5)}" text-anchor="middle" font-size="13" fill="#111">${pct<1000?fmtRate(pct)+'%':''}</text><text x="${cx}" y="${H-B+18}" text-anchor="middle" font-size="15">${i+1}</text>`;
      if(!targets.every(v=>same(v,targets[0])))svg+=`<line x1="${cx-groupW*.43}" y1="${Y(targets[i])}" x2="${cx+groupW*.43}" y2="${Y(targets[i])}" stroke="#b33d3c" stroke-width="2.2"/>`;
    }
    if(targets.every(v=>same(v,targets[0])))svg+=`<line x1="${L}" y1="${Y(targets[0])}" x2="${W-R}" y2="${Y(targets[0])}" stroke="#b33d3c" stroke-width="2.2"/>`;
    svg+=`<text x="${(L+W-R)/2}" y="${H-5}" text-anchor="middle" font-size="14">避難所</text></svg>`;
    return `<figure><figcaption>第${round}回${current?'終了時':'（配送なし）'}<span>${current?`配送量 ${totalQty(current.qty)}箱・${fmt(current.minutes)}分`:'—'}</span></figcaption>${svg}</figure>`;
  }).join('');
}
function renderFinalResults(){
  const table=$('r43-final-results'), done=deliveryDone()&&!!policy;
  table.hidden=!done;
  $('r46-resume-observation').hidden=!done||confirmed.length>=3||endedByObservation;
  $('r46-final-basis').hidden=!done||!confirmed.some(r=>r.demand.some((v,i)=>v!==policy.demand[i]))&&(!customCase||customCase.config.targets.every((v,i)=>same(v,policy.targets[i])));
  const actions=$(done?'r45-final-actions':'r45-live-actions');
  if($('r37-reset').parentElement!==actions)actions.appendChild($('r37-reset'));
  if(!done){
    $('r45-final-legend').innerHTML='';$('r45-final-charts').innerHTML='';
    $('r43-final-rows').innerHTML='';
    $('r43-final-totals').innerHTML='';
    return;
  }
  // Use confirmed quantities only, not the original or latest proposed plan.
  const totals=confirmedQty(), secured=securedQty(), demand=policy.demand, targets=policy.targets, initial=policy.initialStock;
  const rounds=[1,2,3].map(n=>confirmed.find(r=>r.round===n));
  $('r43-final-rows').innerHTML=demand.map((d,i)=>`<tr><th scope="row">避難所${i+1}</th><td>${fmt(d,0)}</td><td>${fmt(initial[i],0)}</td>${rounds.map(r=>`<td>${r?fmt(r.qty[i],0):'—'}</td>`).join('')}<td>${fmt(totals[i],0)}</td><td>${fmt(secured[i],0)}</td><td>${fmt(targets[i])}%</td><td>${fmt(100*secured[i]/d)}%</td></tr>`).join('');
  compactFinalCharts();
  const totalDemand=totalQty(demand),totalDelivered=totalQty(totals),totalSecured=totalQty(secured);
  $('r43-final-totals').innerHTML=`<tr><th scope="row">合計</th><td>${fmt(totalDemand,0)}</td><td>${fmt(totalQty(initial),0)}</td>${rounds.map(r=>`<td>${r?fmt(totalQty(r.qty),0):'—'}</td>`).join('')}<td>${fmt(totalDelivered,0)}</td><td>${fmt(totalSecured,0)}</td><td>—</td><td>${fmt(100*totalSecured/totalDemand)}%</td></tr>`;
}
function renderReplan(){
  const n=confirmed.length, done=deliveryDone(), next=n+1;
  renderFinalResults();
  $('r37-rolling').hidden=!n;
  $('r37-confirm-first').disabled=!!n||busy||settling;
  $('r37-confirm-first').textContent=n?'第1回配送確定済み':'第1回配送確定';

  const stage3=n>=2&&!(done&&n===2);
  $('r41-stage3').hidden=!stage3;
  $('r37-stage2-history').hidden=n<2;
  $('r44-stage2-title').textContent=done&&n===1?'配送終了':'第2回配送・再配分';
  const body=$(stage3?'r41-stage3-body':'r41-stage2-body');
  if($('r41-live-stage').parentElement!==body)body.appendChild($('r41-live-stage'));
  for(const round of [2,3]){const el=$(`r41-stage${round}-status`);const fixed=n>=round;el.textContent=fixed?'確定済み':done?'配送不要':'未確定';el.classList.toggle('is-confirmed',fixed);}
  $('r37-stage-title').textContent=done?'全配送確定結果':`第${n}回配送確定後の再配分`;
  $('r32-replan-preview').textContent=replanBusy?'計算中…':done?'再配分を計算':rollingPicked?'再計算':`第${next}回の再配分を計算`;
  $('r32-replan-preview').setAttribute('aria-busy',String(replanBusy));
  $('r41-result-title').textContent=done?`第${n}回配送確定結果`:`第${next}回配送計画`;
  $('r41-plot-title').textContent=next===2?'第2・3回の配送候補':'第3回の配送候補';
  $('r41-bar-title').textContent=done?'全配送の累積供給率':`第${next}回以降の避難所別配送計画（累積）`;
  $('r37-history').innerHTML=confirmed.map(r=>`<div>第${r.round}回 確定 ｜ 計画${r.planId} ｜ ${totalQty(r.qty)}箱 ｜ ${fmt(r.minutes)}分${r.replenishment!=null?` ｜ 次回への追加補給 ${r.replenishment}箱・車両増減 ${r.additionalVehicles>0?'+'+r.additionalVehicles:r.additionalVehicles}台`:''}</div>`).join('');
  $('r32-replan-metrics').innerHTML=[['累積確定配送量',`${totalQty(confirmedQty())}箱`],['残存在庫',`${stockBefore()}箱`],['車両数',`${fleetBefore()}台`],['残り配送回数',`${done?0:3-n}回`]].map(([k,v])=>`<div><span>${k}</span><strong>${v}</strong></div>`).join('');
  $('r37-replan-controls').hidden=done; $('r39-observe').hidden=!n||done; $('r47-rolling-help').hidden=done;
  $('r37-add-vehicles').min=String(-fleetBefore());
  $('r37-add-vehicles').max=String(Math.max(0,10-fleetBefore()));
  ['r32-replenishment','r37-add-vehicles','r32-next-priority','r46-rolling-delta','r46-rolling-keep','r46-detour','r46-road-reset'].forEach(id=>$(id).disabled=replanBusy||settling||done);
  if(n)observationIds().forEach(id=>$(id).disabled=replanBusy||settling||done);
  $('r32-replan-preview').disabled=settling||replanBusy||!n||done;
  $('r37-confirm-next').hidden=done;
  $('r37-confirm-next').textContent=`第${next}回配送確定`;
  $('r37-confirm-next').disabled=settling||replanBusy||!rollingPicked||!usedRounds(rollingPicked).includes(next);
  root.querySelectorAll('.r32-setting-panel input,.r32-setting-panel button,#r32-delta button,#r32-recalculate,#r32-priority button,#r46-keep').forEach(el=>el.disabled=!!n||busy||settling);
}
function render(){
  renderSupplyTotals();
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
  document.querySelectorAll('[data-r32-result]').forEach(node=>{node.hidden=!c||(node.id==='r37-rolling'&&!confirmed.length);});
  const hint=$('r32-calc-message');
  $('r32-recalculate').hidden=false;
  $('r32-recalculate').textContent=busy?'計算中…':'計算';
  $('r32-recalculate').setAttribute('aria-busy',String(busy));
  // Distinguish a matching verified archive from a newly solved result.
  hint.textContent=busy?'計算中…':calculationError||(c?(String(c.result.method||'').startsWith('rev32 MATLAB')?'表示完了（保存済み計算結果）':c.result.fullFront?`計算完了（配送候補 ${c.result.front.length}案）`:'計算完了（探索範囲内）'):'');
  if(!c){renderReplan();return;}
  const picked=selectedPlan(c);
  if(!picked)return;
  $('r32-plot-popup').hidden=true;
  buildScatterPlot(c,picked);
  renderPlanChart();
  renderReplan();
  // Legacy detailed route dump removed by operator request.
}
async function recalculate(){
  if(busy||confirmed.length)return;
  const targets=activeTargets();
  if(!state.demand.every(v=>validQuantity(v,1))||!state.initialStock.every(v=>validQuantity(v,0))){
    $('r32-calc-message').textContent='必要量は1以上、初期備蓄量は0以上の整数（10,000箱以下）を入力してください';return;
  }
  if(state.demand.every((d,i)=>state.initialStock[i]>=d)){
    $('r32-calc-message').textContent='全避難所の必要量を充足しているため、追加配送は不要です';return;
  }
  if(targets.some(v=>!Number.isFinite(v)||v<0||v>95)||state.gamma.some(v=>!Number.isFinite(v)||v<1||v>10)){
    $('r32-calc-message').textContent='目標配分率と緊急度の入力値を確認してください';return;
  }
  if(!Number.isInteger(state.depotStock)||state.depotStock<0||state.depotStock>1000||!Number.isInteger(state.initialFleet)||state.initialFleet<1||state.initialFleet>10||!Number.isInteger(state.capacity)||state.capacity<1||state.capacity>20){$('r32-calc-message').textContent='拠点在庫・車両数・積載容量を確認してください';return;}
  const signature=inputSignature();
  const body={gamma:[...state.gamma],targets,demand:[...state.demand],initialStock:[...state.initialStock],delta:state.delta,sigma:state.sigma,depotStock:state.depotStock,initialFleet:state.initialFleet,capacity:state.capacity,keep:state.keep,adoptAspiration:state.adoptAspiration,strictRepresentative:true};
  invalidateInitial();busy=true;$('r32-recalculate').disabled=true;render();
  try{
    const result=await runJob('/api/rev32-example-recalculate',body,'initial',message=>{$('r32-calc-message').textContent=message;});
    if(!result?.front?.length)throw Error('計算結果を取得できませんでした');
    if(inputSignature()!==signature){calculationError='条件が変更されました もう一度計算してください';return;}
    customCase={config:{gamma:body.gamma,demand:body.demand,initialStock:body.initialStock,stock:body.depotStock,depotStock:body.depotStock,initialFleet:body.initialFleet,capacity:body.capacity,keep:body.keep,target:result.targets[0],targets:result.targets.map(v=>100*v),
        delta:result.delta,sigmaStop:body.sigma},result};
    customSignature=signature;
    state.manualPlanId=null;
  }catch(err){calculationError=err.message||'再計算に失敗しました';}
  finally{busy=false;$('r32-recalculate').disabled=false;render();}
}
$('r32-recalculate').addEventListener('click',recalculate);
$('r46-keep').addEventListener('change',()=>{if(busy||confirmed.length)return;state.keep=$('r46-keep').value==='yes';invalidateInitial();render();});

$('r32-target-mode').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-mode]'); if(!btn)return;
  if(state.targetMode===btn.dataset.mode)return;
  state.targetMode=btn.dataset.mode;
  invalidateInitial();
  render();
});
$('r32-target-fixed').addEventListener('input',()=>{state.fixedTarget=Number($('r32-target-fixed').value)||0;invalidateInitial();render();});
$('r32-delta').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-value]'); if(!btn)return;
  if(state.delta===Number(btn.dataset.value))return;
  state.delta=Number(btn.dataset.value); invalidateInitial(); render();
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
  invalidateInitial();
  renderEditableGrids();render();
});
$('r32-gamma-fixed').addEventListener('input',()=>{
  state.gammaUniform=Number($('r32-gamma-fixed').value)||0;
  if(state.gammaSettingMode==='uniform')state.gamma=Array(6).fill(state.gammaUniform);
  invalidateInitial();render();
});

const replanButton=$('r32-replan-preview');
function clearReplan(){
  if(confirmed.length)return;
  $('r32-replan-result').hidden=true;
  $('r32-replan-plot-popup').hidden=true;
  $('r32-replan-note').textContent='';
}
$('r37-confirm-first').addEventListener('click',async()=>{
  if(confirmed.length||busy||settling)return;
  const c=activeCase(),p=c&&selectedPlan(c);if(!p)return;
  settling=true;renderReplan();
  try{
    $('r37-initial-lock').textContent='';
    policy={...c.config,demand:[...c.config.demand],initialStock:[...c.config.initialStock],targets:[...c.config.targets],gamma:[...c.config.gamma],travel:DEFAULT_TRAVEL,delta:c.config.delta};
    const r=await settlePlan(p,1,policy,policy.depotStock,policy.initialFleet);
    state.manualPlanId=p.id;confirmed.push(r);setObservation(policy);resetReplenishment();$('r32-next-priority').value=state.priority;render();await refreshSummary();
    $(deliveryDone()?'r43-final-results':'r37-rolling').scrollIntoView({behavior:'smooth',block:'start'});
  }catch(e){$('r37-initial-lock').textContent=e.message;}
  finally{settling=false;renderReplan();}
});
function showReplanPlan(plan,locked=false){
  if(!rollingResult)return;
  rollingPicked=plan;
  const demand=rollingInput?.policy.demand||policy.demand;const currentTargets=rollingInput?.policy.targets||policy.targets;
  const fixed=confirmed, fixedSet=new Set(fixed.map(r=>r.round));
  const pending={...plan,routes:(plan.routes||[]).filter(rt=>!fixedSet.has(Number(rt.round)))};
  const already=confirmedQty();
  const added=Array.from({length:6},(_,i)=>usedRounds(pending).reduce((a,r)=>a+roundQuantities(pending,r)[i],0));
  $('r32-replan-summary').textContent=locked?`全配送 ${totalQty(already)}箱 ｜ 累積所要時間 ${fmt(confirmed.reduce((sum,r)=>sum+r.minutes,0))}分`:`計画${plan.id} ｜ 確定済み ${totalQty(already)}箱 ｜ 未確定 ${totalQty(added)}箱 ｜ 累積 ${totalQty(already)+totalQty(added)}箱`;
  renderDeliveryBars('r32-replan-chart','r32-replan-legend',pending,demand,currentTargets,fixed,confirmed.length+1,policy.initialStock);
  const current=locked?confirmed.at(-1):null,activeRound=current?.round||confirmed.length+1;
  $('r41-route-wrap').hidden=false;
  $('r32-replan-routes').innerHTML=summaryRows(pending,confirmed);
  renderRouteMaps('r47-route-next',current?.routes||roundRoutes(pending,activeRound),activeRound,current?.travel||rollingInput?.policy.travel||policy.travel,locked);
  const front=rollingResult.front?.length?rollingResult.front:[rollingResult.plan];
  $('r32-replan-plot').closest('.r32-plot-panel').hidden=locked;
  if(!locked)buildScatterPlot({result:{front}},plan,'r32-replan-plot',rollingInput.priority,p=>{if(!replanBusy)showReplanPlan(p);});
  $('r32-replan-result').hidden=false;
  renderReplan();
}
async function executeReplan(){
  if(settling||replanBusy||!confirmed.length||deliveryDone())return;
  const add=Number($('r32-replenishment').value),extra=Number($('r37-add-vehicles').value),priority=$('r32-next-priority').value;
  const note=$('r32-replan-note');
  if(!Number.isInteger(add)||add<0||add>1000||!Number.isInteger(extra)||extra+fleetBefore()<0||extra+fleetBefore()>10){note.textContent='追加補給量・車両増減数を確認してください（0～10台）';return;}
  const through=confirmed.length;
  const observed=currentObservation();const body={...observed,throughRound:through,replenishment:add,additionalVehicles:extra,received:securedQty(),history:confirmed.map(r=>({...r})),priority};
  rollingPicked=null;rollingResult=null;rollingInput=null;
  $('r39-ex-post').hidden=true;
  $('r32-replan-result').hidden=true;$('r32-replan-plot-popup').hidden=true;
  replanBusy=true;renderReplan();$('r37-reset').disabled=true;
  
  note.textContent='計算中…';
  try{
    const result=await runJob('/api/rev32-example-replan',body,'rolling',message=>{note.textContent=message;});
    if(result.stopped){
      showSummary(result.summary);
      if(result.meta.stopReason==='no_active'){
        Object.assign(confirmed[confirmed.length-1],{replenishment:add,additionalVehicles:extra});
        policy={...observed,targets:result.targets.map(v=>100*v)};
        endedByObservation=true;note.textContent='';renderReplan();$('r43-final-results').scrollIntoView({behavior:'smooth',block:'start'});
      }else note.textContent=`配送停止：${reasonLabels[result.meta.stopReason]||result.meta.stopReason}。条件変更後は同じ回から再計算できます`;
      return;
    }
    if(!result?.plan)throw Error('計算結果が得られませんでした');
    rollingResult=result;rollingInput={add,extra,priority,policy:{...observed,targets:result.targets.map(v=>100*v),delta:result.delta}};showReplanPlan(result.plan);
    note.textContent=result.completeFront?'':'計算完了（探索範囲内）';
  }catch(error){note.textContent=`再配分の計算未完了：${error.message||'計算エラー'}`;}
  finally{replanBusy=false;$('r37-reset').disabled=false;renderReplan();}
}
replanButton.addEventListener('click',executeReplan);
$('r37-confirm-next').addEventListener('click',async()=>{
  if(settling||replanBusy||!rollingPicked||!rollingInput||deliveryDone())return;
  settling=true;renderReplan();
  try{
    const r=await settlePlan(rollingPicked,confirmed.length+1,rollingInput.policy,stockBefore()+rollingInput.add,fleetBefore()+rollingInput.extra);
    Object.assign(confirmed[confirmed.length-1],{replenishment:rollingInput.add,additionalVehicles:rollingInput.extra});
    policy=rollingInput.policy;confirmed.push(r);resumeEarly=false;setObservation(policy);
    if(confirmed.length===2){
      const [first,second]=confirmed;
      renderDeliveryBars('r37-stage2-chart','r37-stage2-legend',{routes:[]},policy.demand,policy.targets,confirmed.slice(0,2),null,policy.initialStock);
      $('r41-stage2-summary').textContent=`計画${second.planId} ｜ 第2回 ${totalQty(second.qty)}箱・${fmt(second.minutes)}分 ｜ 累積 ${totalQty(confirmedQty())}箱 ｜ 残存在庫 ${stockBefore()}箱`;
      $('r41-stage2-rows').innerHTML=summaryRows({routes:[]},confirmed.slice(0,2));
      renderRouteMaps('r47-route-second',second.routes,2,second.travel,true);
      $('r32-replan-result').hidden=true;$('r39-ex-post').hidden=true;
    }else{
      showReplanPlan(rollingPicked,true);
    }
    rollingPicked=null;rollingResult=null;rollingInput=null;
    $('r32-replan-plot-popup').hidden=true;resetReplenishment();
    $('r32-replan-note').textContent='';
    renderReplan();
    if(confirmed.length===2&&!deliveryDone())$('r41-stage3').scrollIntoView({behavior:'smooth',block:'start'});
    if(deliveryDone())$('r43-final-results').scrollIntoView({behavior:'smooth',block:'start'});
    await refreshSummary();
  }catch(e){$('r32-replan-note').textContent=e.message;}
  finally{settling=false;renderReplan();}
});
for(const id of ['r32-replenishment','r37-add-vehicles','r32-next-priority','r46-rolling-delta','r46-rolling-keep'])$(id).addEventListener('change',invalidateRolling);
$('r46-detour').addEventListener('click',()=>{if(replanBusy||settling)return;renderRoadInputs(DEFAULT_TRAVEL.map((row,i)=>row.map((v,j)=>v*((i===1||i===2||j===1||j===2)?2:1))));invalidateRolling();});
$('r46-road-reset').addEventListener('click',()=>{if(replanBusy||settling)return;renderRoadInputs(DEFAULT_TRAVEL);invalidateRolling();});
$('r46-resume-observation').addEventListener('click',()=>{
  if(!deliveryDone()||confirmed.length>=3||endedByObservation||settling||replanBusy)return;
  resumeEarly=true;setObservation(policy);resetReplenishment();$('r39-ex-post').hidden=true;renderReplan();
  $('r39-observe').open=true;$(confirmed.length===1?'r37-rolling':'r41-stage3').scrollIntoView({behavior:'smooth',block:'start'});
});
$('r37-reset').addEventListener('click',()=>{if(replanBusy||settling)return;$('r37-initial-lock').textContent='';confirmed=[];endedByObservation=false;resumeEarly=false;rollingResult=null;rollingPicked=null;rollingInput=null;policy=null;$('r39-ex-post').hidden=true;$('r37-stage2-history').hidden=true;invalidateInitial();resetReplenishment();clearReplan();render();});
$('r46-keep').value='yes';renderSupplyInputs();renderEditableGrids();render();
})();
