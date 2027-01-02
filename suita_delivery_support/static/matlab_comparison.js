(()=>{
'use strict';
if(window.__suitaMatlabComparisonInitialized)return;
window.__suitaMatlabComparisonInitialized=true;
const root=document.getElementById('matlab-comparison');
if(!root)return;
const $=id=>document.getElementById(id);
// The example operates with one fixed allocation policy.
const EXAMPLE_DEFAULTS=JSON.parse($('r62-example-defaults').textContent);
const PRESETS=JSON.parse($('r62-example-presets').textContent);
let presetId='time';
const activePreset=()=>PRESETS[presetId];
const verifying=()=>activePreset().verification===true;
const ALLOCATION_POLICY=EXAMPLE_DEFAULTS.allocationPolicy;
const DEFAULT_GAMMA=[...EXAMPLE_DEFAULTS.gamma];
const DEFAULT_REPLENISHMENT=EXAMPLE_DEFAULTS.replenishment;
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
let confirmed=[], rollingResult=null, rollingPicked=null, rollingInput=null, settling=false, endedByObservation=false;
const DEFAULT_DEMAND=[...EXAMPLE_DEFAULTS.demand];
const DEFAULT_INITIAL_STOCK=[...EXAMPLE_DEFAULTS.initialStock];
const XY=[[0,0],...EXAMPLE_DEFAULTS.xy];
const DEFAULT_TRAVEL=XY.map(([x,y])=>XY.map(([u,v])=>2*(Math.abs(x-u)+Math.abs(y-v))));
let policy=null;
function invalidateRolling(){
  if(rollingPicked&&!replanBusy){rollingPicked=null;rollingResult=null;rollingInput=null;$('r32-replan-result').hidden=true;$('r32-replan-note').textContent='';clearRouteMap('r47-route-next');}
  renderReplan();
}
// In the simplified example, only replenishment and the priority change.
// Demand, targets, urgency, travel, allocation tolerance, and fleet are fixed
// to the confirmed initial scenario. The full city workflow is independent.
function currentObservation(){
  return {demand:[...policy.demand],targets:[...policy.targets],gamma:[...policy.gamma],
    travel:policy.travel.map(row=>[...row]),initialStock:[...policy.initialStock],
    depotStock:policy.depotStock,initialFleet:policy.initialFleet,capacity:policy.capacity,
    delta:policy.delta,allocationPolicy:ALLOCATION_POLICY,keep:true,adoptAspiration:false};
}

async function post(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const data=await response.json();if(!response.ok)throw Error(data.error||'入力を確認してください');return data;}
const reasonLabels={horizon:'配送回数上限',stock_exhausted:'在庫切れ',no_active:'追加配送対象なし',no_vehicle:'車両不足',required_visits_infeasible:'必須訪問条件を満たせない'};
function showSummary(summary){const el=$('r39-ex-post');el.hidden=false;el.textContent=`${summary.stopReason?'実績評価':'現時点で終了した場合の実績評価'} ｜ 累積所要時間 ${fmt(summary.F2ex)}分 ｜ 早期供給指標 ${fmt(summary.F3ex,4)} ｜ 残庫 ${summary.endStock}箱 ｜ 目標未達 ${summary.belowAspiration.length}か所${summary.stopReason?' ｜ 停止理由：'+reasonLabels[summary.stopReason]:''}`;}
async function refreshSummary(){if(!policy||!confirmed.length)return;try{const summary=await post('/api/example-ex-post',{history:confirmed,demand:policy.demand,initialStock:policy.initialStock,targets:policy.targets.map(x=>x/100),gamma:policy.gamma,stock:stockBefore(),fleet:fleetBefore(),capacity:policy.capacity});if(summary.stopReason||confirmed.length===3)showSummary(summary);else $('r39-ex-post').hidden=true;}catch(e){$('r39-ex-post').hidden=false;$('r39-ex-post').textContent=e.message;}}
function priorityPick(front,priority){return window.DeliverySelection.choose(front,priority);}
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
const deliveryDone=()=>confirmed.length===3||fullySupplied()||endedByObservation;
const stockBefore=()=>(policy?.depotStock??state.depotStock)+confirmed.reduce((a,r)=>a+(r.replenishment||0)-totalQty(r.qty),0);
const fleetBefore=()=>policy?.initialFleet??state.initialFleet;
const state={
  demand:[...DEFAULT_DEMAND],initialStock:[...DEFAULT_INITIAL_STOCK],depotStock:EXAMPLE_DEFAULTS.depotStock,initialFleet:EXAMPLE_DEFAULTS.initialFleet,capacity:EXAMPLE_DEFAULTS.capacity,keep:EXAMPLE_DEFAULTS.keep,adoptAspiration:false,
  targetMode:'fixed',
  fixedTarget:EXAMPLE_DEFAULTS.targets[0],
  targets:[...EXAMPLE_DEFAULTS.targets],
  gamma:[...DEFAULT_GAMMA],
  gammaSettingMode:'byShelter',
  gammaSaved:[...DEFAULT_GAMMA],
  gammaUniform:1,
  delta:EXAMPLE_DEFAULTS.delta,
  sigma:EXAMPLE_DEFAULTS.sigma,
  priority:activePreset().priority,
  manualPlanId:null,
};
const fmt=(v,d=1)=>Number(v).toLocaleString('ja-JP',{maximumFractionDigits:d,minimumFractionDigits:(d===0?0:0)});
const gammaMode=()=>state.gamma.every(v=>Math.abs(Number(v)-Number(state.gamma[0]))<1e-9)?'uniform':'vary';
const same=(a,b)=>Math.abs(Number(a)-Number(b))<1e-9;
const activeTargets=()=>state.targetMode==='fixed'?Array(6).fill(Number(state.fixedTarget)||0):state.targets.map(v=>Number(v)||0);
const inputSignature=()=>JSON.stringify({demand:state.demand,initialStock:state.initialStock,gamma:state.gamma.map(Number),targets:activeTargets(),delta:Number(state.delta),sigma:Number(state.sigma),depotStock:state.depotStock,initialFleet:state.initialFleet,capacity:state.capacity,keep:state.keep,allocationPolicy:ALLOCATION_POLICY,adoptAspiration:state.adoptAspiration});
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
  for(const id of ['r47-route-first','r47-route-second','r47-route-next'])clearRouteMap(id);
}
function scheduledReplenishment(){
  if(!verifying())return DEFAULT_REPLENISHMENT;
  return activePreset().replenishments[Math.max(0,confirmed.length-1)]??0;
}
function resetReplenishment(){
  $('r32-replenishment').value=String(scheduledReplenishment());
  if(verifying())$('r32-next-priority').value=activePreset().priority;
}
function renderPresetSelection(){
  switchButtons('r60-case-options',presetId,'case');
  root.dataset.verification=String(verifying());
  const detail=$('r60-case-detail');
  detail.hidden=!verifying();
  detail.textContent=verifying()
    ?'全3回で選択した優先基準を使用　｜　追加補給：第1回後 '+activePreset().replenishments[0]+'箱、第2回後 '+activePreset().replenishments[1]+'箱'
    :'';
}
function resetScenario(){
  confirmed=[];endedByObservation=false;
  rollingResult=null;rollingPicked=null;rollingInput=null;policy=null;
  $('r37-initial-lock').textContent='';
  $('r39-ex-post').hidden=true;$('r37-stage2-history').hidden=true;
  $('r32-plot-popup').hidden=true;
  invalidateInitial();resetReplenishment();clearReplan();
}
function loadPreset(id){
  if(!Object.prototype.hasOwnProperty.call(PRESETS,id)||busy||replanBusy||settling)return;
  if(id===presetId)return;
  if(confirmed.length&&!deliveryDone()&&!window.confirm('確定済み配送をリセットして別の例題に切り替えますか？'))return;
  presetId=id;
  const p=activePreset(), d=p.inputs;
  Object.assign(state,{demand:[...d.demand],initialStock:[...d.initialStock],
    depotStock:d.depotStock,initialFleet:d.initialFleet,capacity:d.capacity,keep:d.keep,
    adoptAspiration:false,targetMode:'fixed',fixedTarget:d.targets[0],targets:[...d.targets],
    gamma:[...d.gamma],gammaSettingMode:'byShelter',gammaSaved:[...d.gamma],gammaUniform:1,
    delta:d.delta,sigma:d.sigma,priority:p.priority,manualPlanId:null});
  $('r32-target-fixed').value=String(state.fixedTarget);
  $('r32-gamma-fixed').value=String(state.gammaUniform);
  $('r32-next-priority').value=p.priority;
  resetScenario();
  renderSupplyInputs();renderEditableGrids();render();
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
  s+=`<text x="25" y="${(T+H-B)/2}" font-size="21" text-anchor="middle" fill="#111111" transform="rotate(-90 25 ${(T+H-B)/2})">不足度指標 F3</text>`;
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
      if(!verifying()){
        if(onPick)onPick(plan);else{if(confirmed.length)return;state.manualPlanId=plan.id;clearReplan();render();}
      }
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
  popup.innerHTML=`<button type="button" aria-label="閉じる">×</button><strong>計画${plan.id}</strong><br>配送時間：${fmt(plan.f2)}分<br>配送回数：${usedRounds(plan).length}回<br>総配送量：${fmt(plan.total,0)}箱<br>不足度指標：${fmt(plan.f3,3)}`;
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
// One round, one grid. The animation uses the very same route orders, quantities,
// directed travel matrix and service-time coefficients as the confirmed plan.
// The visual clock is accelerated; it does not affect any optimization or settlement.
const routePlayers=new Map();
const ROUTE_COLORS=['#176baf','#2f8049','#b24630','#7551a0','#137c80','#a35a14','#394c63','#b02c75','#747d22','#725344'];
function clearRouteMap(id){
 const player=routePlayers.get(id);
 if(player){player.pause();routePlayers.delete(id);}
 $(id).innerHTML='';
}
// Assign distinct lanes on each horizontal/vertical road. Lane assignment is
// graphical only; route order, Manhattan travel matrix and durations are untouched.
function buildGridRouteTracks(sorted,matrix,geo){
 const {X,Y,L,T,R,B}=geo, node=n=>[X(XY[n][0]),Y(XY[n][1])];
 const groups=new Map();
 const tracks=sorted.map((rt,index)=>{
  const color=ROUTE_COLORS[(Number(rt.truck)-1)%ROUTE_COLORS.length];
  const seq=[0,...rt.stops.map(st=>Number(st.id)),0];
  const parked=[65+index*50,493],legs=[],segments=[],deliveries=[];
  for(let j=1;j<seq.length;j++){
   const a=node(seq[j-1]),b=node(seq[j]),back=j===seq.length-1;
   const pivot=back?[a[0],b[1]]:[b[0],a[1]];
   const runs=[];
   for(const [p,q] of [[a,pivot],[pivot,b]]){
    if(p[0]===q[0]&&p[1]===q[1])continue;
    const axis=p[1]===q[1]?'h':'v',fixed=axis==='h'?p[1]:p[0],vary=axis==='h'?0:1;
    const run={p,q,axis,fixed,lo:Math.min(p[vary],q[vary]),hi:Math.max(p[vary],q[vary]),truck:Number(rt.truck),back,order:j};
    const groupKey=axis+':'+fixed;
    if(!groups.has(groupKey))groups.set(groupKey,[]);
    groups.get(groupKey).push(run);runs.push(run);
   }
   legs.push({a,b,back,runs,fromNode:seq[j-1],toNode:seq[j]});
  }
  return {rt,color,seq,parked,legs,segments,deliveries};
 });
 let minGap=6;
 for(const group of groups.values()){
  // Allocate outbound first and then return; overlapping intervals NEVER
  // occupy the same lane, even when they belong to the same truck.
  group.sort((a,b)=>Number(a.back)-Number(b.back)||a.truck-b.truck||a.order-b.order);
  const lanes=[];
  for(const run of group){
   let i=lanes.findIndex(lane=>!lane.some(v=>Math.min(run.hi,v.hi)-Math.max(run.lo,v.lo)>1e-8));
   if(i<0){i=lanes.length;lanes.push([]);}
   lanes[i].push(run);run.lane=i;
  }
  const count=lanes.length,gap=count>1?Math.min(6,24/(count-1)):6;
  if(count>1)minGap=Math.min(minGap,gap);
  for(const run of group){
   const boundary=run.axis==='h'?(run.fixed===T?1:run.fixed===B?-1:0):(run.fixed===L?1:run.fixed===R?-1:0);
   const offset=boundary?boundary*(3+run.lane*gap):(run.lane-(count-1)/2)*gap;
   run.offset=offset;
   const shift=p=>run.axis==='h'?[p[0],p[1]+offset]:[p[0]+offset,p[1]];
   run.start=shift(run.p);run.end=shift(run.q);
  }
 }
 const strokeWidth=Math.min(3.2,Math.max(1.35,minGap-1.15));
 for(const track of tracks){
  let time=0,loaded=0;
  function stay(kind,at,mins,label,delivered=loaded,angle=0){
   track.segments.push({from:time,to:time+mins,kind,at,label,delivered,angle});time+=mins;
  }
  stay('loading',track.parked,5,'積込作業');
  for(let j=0;j<track.legs.length;j++){
   const leg=track.legs[j],runs=leg.runs;
   // At a right-angle junction connect the two lane centerlines at their
   // intersection, instead of sending a diagonal segment outside the grid.
   if(runs.length===2){
    const [first,second]=runs;
    const corner=first.axis==='h'?[second.start[0],first.end[1]]:[first.end[0],second.start[1]];
    first.end=corner;second.start=corner;
   }
   const pts=[leg.a,...runs.flatMap(run=>[run.start,run.end]),leg.b].filter((p,i,arr)=>!i||p[0]!==arr[i-1][0]||p[1]!==arr[i-1][1]);
   const length=pts.slice(1).reduce((sum,p,i)=>sum+Math.hypot(p[0]-pts[i][0],p[1]-pts[i][1]),0);
   leg.pts=pts;leg.length=length;
   const dt=Number(matrix[leg.fromNode][leg.toNode]);
   track.segments.push({from:time,to:time+dt,kind:'travel',pts,length,label:leg.back?'拠点へ帰着中':`避難所${circled(leg.toNode)}へ移動中`,delivered:loaded});
   time+=dt;
   if(!leg.back){
    const q=Number(track.rt.stops[j].qty),lastRun=runs[runs.length-1];
    const angle=lastRun?Math.atan2(lastRun.q[1]-lastRun.p[1],lastRun.q[0]-lastRun.p[0])*180/Math.PI:0;
    stay('service',leg.b,5+.5*q,`避難所${circled(leg.toNode)}で荷卸し・作業`,loaded,angle);
    loaded+=q;track.deliveries.push({shelter:leg.toNode,at:time});
   }
  }
  track.valid=Math.abs(time-Number(track.rt.minutes))<1e-6;
 }
 return {tracks,strokeWidth,groups};
}
function renderRouteMaps(id,routes,round,travel,locked=false){
 const el=$(id),previous=el.querySelector('details.r47-route-section');
 const expanded=previous?.open&&Number(previous.dataset.round)===round;
 const matrix=travel||DEFAULT_TRAVEL, sorted=[...routes].sort((a,b)=>a.truck-b.truck);
 const key=JSON.stringify([round,locked,sorted,matrix]);
 if(routePlayers.get(id)?.key===key)return;
 clearRouteMap(id);
 // A true square plotting area: 7×7 cells, with identical x/y scale.
 const W=520,H=520,L=57,T=32,step=59,R=L+7*step,B=T+7*step;
 const X=x=>L+x*step,Y=y=>B-y*step,node=n=>[X(XY[n][0]),Y(XY[n][1])];
 const duration=routeTime(sorted),{tracks,strokeWidth}=buildGridRouteTracks(sorted,matrix,{X,Y,L,T,R,B});
 const clipId=id+'-route-grid';
 let svg=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="xMidYMid meet" role="img" aria-label="第${round}回 全車両の輸送経路"><rect width="${W}" height="${H}" fill="#fff"/><defs><clipPath id="${clipId}"><rect x="${L}" y="${T}" width="${R-L}" height="${B-T}"/></clipPath>`;
 tracks.forEach((v,i)=>{svg+=`<marker id="${id}-m${i}" markerUnits="userSpaceOnUse" markerWidth="7" markerHeight="7" refX="6" refY="3.5" orient="auto"><path d="M0 0.5L7 3.5L0 6.5Z" fill="${v.color}"/></marker>`;});
 svg+='</defs>';
 svg+=`<rect data-grid-boundary="true" x="${L}" y="${T}" width="${R-L}" height="${B-T}" fill="#fafcfd" stroke="#748692" stroke-width="1.6"/>`;
 for(let i=0;i<=7;i++)svg+=`<path d="M${X(i)} ${B}V${T} M${L} ${Y(i)}H${R}" fill="none" stroke="#c8d1d8" stroke-width="1.1"/><text x="${X(i)}" y="${B+22}" text-anchor="middle" font-size="13" fill="#45535e">${i}</text><text x="${L-32}" y="${Y(i)+4.5}" text-anchor="middle" font-size="13" fill="#45535e">${i}</text>`;
 svg+=`<g clip-path="url(#${clipId})">`;
 tracks.forEach((v,i)=>{
  svg+=`<g data-route-track="${i}" opacity="1">`;
  v.legs.forEach(({pts,back,runs})=>{
   if(pts.length<2)return;
   svg+=`<polyline points="${pts.map(p=>p.join(',')).join(' ')}" fill="none" stroke="${v.color}" stroke-width="${strokeWidth}" stroke-linecap="round" stroke-linejoin="round" ${back?'stroke-dasharray="6 5"':''}/>`;
   for(const run of runs){
    const [x,y]=run.start,[u,w]=run.end,dx=u-x,dy=w-y;
    if(Math.hypot(dx,dy)>23)svg+=`<line x1="${x+dx*.35}" y1="${y+dy*.35}" x2="${x+dx*.56}" y2="${y+dy*.56}" stroke="${v.color}" stroke-width="${Math.min(strokeWidth,2.4)}" marker-end="url(#${id}-m${i})"/>`;
   }
  });
  svg+='</g>';
 });
 svg+='</g>';
 XY.forEach((_,n)=>{
  const [x,y]=node(n),visit=tracks.find(v=>v.seq.includes(n));
  if(n===0){
   // Compact warehouse/house icon with roof, facade, window and cargo door.
   svg+=`<g data-depot-marker="true" transform="translate(${x} ${y-10})"><title>輸送拠点</title><rect x="-24" y="-23" width="48" height="49" rx="8" fill="#fff" opacity=".96"/><path d="M-21 -7L0 -25L21 -7Z" fill="#274862" stroke="#142f46" stroke-width="1.5" stroke-linejoin="round"/><path d="M0 -25L21 -7H5Z" fill="#3d6782"/><rect x="-17.5" y="-7" width="35" height="28" rx="2" fill="#f6d378" stroke="#274862" stroke-width="1.6"/><path d="M-21 -7H21" stroke="#142f46" stroke-width="2.2" stroke-linecap="round"/><rect x="-12.5" y="-2" width="8" height="7" rx="1" fill="#fff" stroke="#466983" stroke-width="1.1"/><path d="M-8.5 -2V5M-12.5 1.5H-4.5" stroke="#466983" stroke-width=".7"/><rect x="1" y="-.5" width="12" height="11" rx="1" fill="#587181" stroke="#274862" stroke-width="1"/><path d="M2 3H12M2 6H12" stroke="#aabdc7" stroke-width=".9"/><rect x="-17" y="11" width="34" height="10" rx="1.3" fill="#274862"/><text x="0" y="19" text-anchor="middle" font-size="10" font-weight="700" fill="#fff">拠点</text></g>`;
  }else{
   // All shelter circles stay white, including after unloading.
   svg+=`<circle data-shelter-marker="${n}" cx="${x}" cy="${y}" r="15.5" fill="#fff" stroke="${visit?.color||'#99a9b4'}" stroke-width="${visit?2.7:1.6}"/><text x="${x}" y="${y+5.3}" text-anchor="middle" font-size="17" font-weight="700" fill="#111" pointer-events="none">${n}</text>`;
  }
 });
 // Clearly separated waiting bay (not part of the road grid).
 svg+='<rect x="30" y="477" width="460" height="33" rx="6" fill="#edf2f5" stroke="#a8b5bf"/><text x="480" y="498" text-anchor="end" font-size="13" font-weight="600" fill="#263746">拠点待機</text>';
 tracks.forEach((v,i)=>{
  const [x,y]=v.parked;
  // Top-down articulated cargo-truck icon; the body turns with the path
  // while its identifying number remains upright.
  svg+=`<g data-truck-marker="${i}" transform="translate(${x} ${y})"><title>${v.rt.truck}号車</title><g data-truck-body="${i}" transform="rotate(0)"><rect x="-21" y="-12" width="42" height="24" rx="6" fill="white" opacity=".92"/><g fill="#243746"><rect x="-16" y="-11" width="8" height="4" rx="1.4"/><rect x="-16" y="7" width="8" height="4" rx="1.4"/><rect x="8" y="-10.5" width="7.5" height="4" rx="1.4"/><rect x="8" y="6.5" width="7.5" height="4" rx="1.4"/></g><rect x="-19" y="-8.5" width="25" height="17" rx="2.8" fill="${v.color}" stroke="#203746" stroke-width="1.2"/><rect x="-16.5" y="-6.3" width="20" height="12.6" rx="1.6" fill="white" opacity=".13" stroke="white" stroke-width=".8"/><path d="M6 -7.8H14Q19 -7.8 19 -3.5V3.5Q19 7.8 14 7.8H6Z" fill="${v.color}" stroke="#203746" stroke-width="1.2"/><rect x="10" y="-5.3" width="6.4" height="10.6" rx="1.8" fill="#cbe7f3" stroke="#2e5169" stroke-width=".8"/><path d="M17 -4.5V-1.5M17 1.5V4.5" stroke="#fff6d0" stroke-width="1.7" stroke-linecap="round"/><path d="M-19 -5.5V-2.8M-19 2.8V5.5" stroke="#f4b6a4" stroke-width="1.5"/><g transform="translate(-6.5 0)"><text data-truck-number="${i}" transform="rotate(0)" y="4" text-anchor="middle" font-size="12" font-weight="800" fill="#fff" pointer-events="none">${v.rt.truck}</text></g></g></g>`;
 });
 svg+='</svg>';
 const cards=tracks.map((v,i)=>`<div class="r50-vehicle" style="--truck-color:${v.color}"><div class="r50-vehicle-top"><span style="color:${v.color}">${v.rt.truck}号車</span><span>${fmt(v.rt.minutes,3)}分</span></div><div class="r50-vehicle-path">${v.seq.map(n=>n===0?'拠点':circled(n)).join(' → ')}</div><div class="r50-vehicle-state" data-vehicle-state="${i}"></div></div>`).join('');
 const canPlay=tracks.length>0&&tracks.every(v=>v.valid)&&duration>0;
 const returnPoints=tracks.map(v=>({truck:Number(v.rt.truck),time:Number(v.rt.minutes),color:v.color,
     at:duration>0?100*Number(v.rt.minutes)/duration:0})).sort((a,b)=>a.at-b.at||a.truck-b.truck);
 const laneEnds=[];
 const marks=returnPoints.map(v=>{
  const labelWidth=27,left=Math.max(0,Math.min(100-labelWidth,v.at-labelWidth/2)),right=left+labelWidth;
  let lane=laneEnds.findIndex(end=>end+2<=left);
  if(lane<0){lane=laneEnds.length;laneEnds.push(right);}else laneEnds[lane]=right;
  const anchor=v.at<13.5?'is-start':v.at>86.5?'is-end':'';
  return `<i aria-hidden="true" class="r51-return-tick" style="--at:${v.at}%;--c:${v.color};--lane:${lane}"></i><button type="button" class="r51-return-point ${anchor}" data-return-time="${v.time}" data-return-truck="${v.truck}" style="--at:${v.at}%;--c:${v.color};--lane:${lane}" aria-pressed="false" aria-label="${v.truck}号車のみ再生（帰着 ${fmt(v.time,3)}分）" title="${v.truck}号車のみ再生" ${canPlay?'':'disabled'}><span>${v.truck}号車</span><strong>${fmt(v.time,3)}分</strong></button>`;
 }).join('');
 el.innerHTML=`<details class="r47-route-section" data-round="${round}"${expanded?' open':''}><summary class="r48-route-summary"><span>第${round}回の輸送経路${locked?'（確定）':''}</span><strong>配送完了時間：${fmt(duration,3)}分</strong></summary><div class="r48-route-content"><div class="r50-route-layout"><div class="r50-map-panel"><div class="r51-grid-heading">格子1区画＝2分</div>${svg}</div><div class="r50-route-info"><div class="r50-transport-controls"><div class="r50-time"><span>経過時間</span><strong data-route-clock>0 / ${fmt(duration)}分</strong></div><div class="r50-play-buttons"><button type="button" data-route-play ${canPlay?'':'disabled'}>配送を実行</button><button type="button" data-route-all aria-pressed="true" class="r53-all-btn" ${canPlay?'':'disabled'}>全車両</button><button type="button" class="r50-rewind" data-route-reset ${canPlay?'':'disabled'}>最初に戻す</button></div><div class="r51-timeline"><div class="r51-return-title">車両別の帰着時点・個別再生</div><input type="range" min="0" max="${duration}" step="any" value="0" aria-label="配送の経過時間（分）" data-route-seek ${canPlay?'':'disabled'}><div class="r51-return-markers" style="--lanes:${Math.max(1,laneEnds.length)}" aria-label="車両別の帰着時点">${marks}</div></div><div class="r50-route-legend" data-route-status role="status">${canPlay?'6分／秒で再生':'再生できる経路がありません'}</div></div><div class="r50-route-legend"><span><i></i>往路・訪問間</span><span><i class="r50-back"></i>帰路</span></div><div class="r50-vehicle-list">${cards}</div></div></div></div></details>`;
 const details=el.querySelector('details.r47-route-section');
 const play=el.querySelector('[data-route-play]'),all=el.querySelector('[data-route-all]'),reset=el.querySelector('[data-route-reset]'),seek=el.querySelector('[data-route-seek]'),clock=el.querySelector('[data-route-clock]'),status=el.querySelector('[data-route-status]');
 const markers=Array.from(el.querySelectorAll('[data-truck-marker]')),bodies=Array.from(el.querySelectorAll('[data-truck-body]')),nums=Array.from(el.querySelectorAll('[data-truck-number]')),states=Array.from(el.querySelectorAll('[data-vehicle-state]')),paths=Array.from(el.querySelectorAll('[data-route-track]'));
 const returns=Array.from(el.querySelectorAll('[data-return-time]'));
 let selectedTruck=null,elapsed=locked&&canPlay?duration:0,playing=false,frame=null,last=null;
 const isActive=v=>selectedTruck===null||Number(v.rt.truck)===selectedTruck;
 const playDuration=()=>selectedTruck===null?duration:Number(tracks.find(isActive)?.rt.minutes||0);
 function position(seg,t){
  if(seg.kind!=='travel')return {p:seg.at,angle:seg.angle||0};
  const {pts,length}=seg;
  let distance=length*Math.max(0,Math.min(1,(t-seg.from)/Math.max(1e-9,seg.to-seg.from)));
  for(let j=1;j<pts.length;j++){
   const a=pts[j-1],b=pts[j],dx=b[0]-a[0],dy=b[1]-a[1],len=Math.hypot(dx,dy);
   if(distance<=len&&len>0)return {p:[a[0]+dx*distance/len,a[1]+dy*distance/len],angle:Math.atan2(dy,dx)*180/Math.PI};
   distance-=len;
  }
  const a=pts[pts.length-2]||pts[0],b=pts[pts.length-1];
  return {p:b,angle:Math.atan2(b[1]-a[1],b[0]-a[0])*180/Math.PI};
 }
 function update(){
  if(!clock)return;
  const end=playDuration(),name=selectedTruck===null?'全車両':`${selectedTruck}号車`;
  clock.textContent=`${fmt(elapsed,1)} / ${fmt(duration,1)}分`;seek.value=String(elapsed);
  seek.style.setProperty('--progress',`${duration>0?100*elapsed/duration:0}%`);
  for(const btn of returns){
   const truck=Number(btn.dataset.returnTruck),on=selectedTruck===truck;
   btn.setAttribute('aria-pressed',String(on));btn.classList.toggle('is-selected',on);
  }
  all?.setAttribute('aria-pressed',String(selectedTruck===null));
  play.textContent=playing?'一時停止':elapsed>=end&&end>0?'再実行':'配送を実行';
  const label=!canPlay?'再生できる経路がありません':elapsed>=end?`${name}が拠点に帰着`:playing?`${name}を再生中（6分／秒）`:`${name}を再生（6分／秒）`;
  if(status.textContent!==label)status.textContent=label;
  for(let i=0;i<tracks.length;i++){
   const v=tracks[i],active=isActive(v),finished=active&&elapsed>=Number(v.rt.minutes),seg=active?v.segments.find(s=>elapsed>=s.from&&elapsed<s.to):null;
   const pos=!active||finished||!seg?{p:v.parked,angle:0}:position(seg,elapsed),[x,y]=pos.p;
   markers[i]?.setAttribute('transform',`translate(${x} ${y})`);
   markers[i]?.setAttribute('opacity',active?'1':'.42');
   bodies[i]?.setAttribute('transform',`rotate(${pos.angle})`);
   nums[i]?.setAttribute('transform',`rotate(${-pos.angle})`);
   paths[i]?.setAttribute('opacity',active?'1':'.15');
   if(states[i]){
    states[i].textContent=!active?'再生対象外':finished?`帰着済み ｜ 配送完了 ${v.rt.total}箱`:elapsed===0?`出発待ち ｜ ${v.rt.total}箱`:`${seg?.label||'待機'} ｜ 配送済 ${seg?.delivered||0}/${v.rt.total}箱`;
    states[i].classList.toggle('is-returned',finished);
   }
  }
 }
 function pause(){
  playing=false;last=null;if(frame!==null){cancelAnimationFrame(frame);frame=null;}update();
 }
 function tick(now){
  if(!playing)return;
  if(!details?.open||!el.isConnected){pause();return;}
  const end=playDuration();
  if(last!==null)elapsed=Math.min(end,elapsed+Math.max(0,now-last)*.006);
  last=now;update();
  if(elapsed>=end){pause();return;}
  frame=requestAnimationFrame(tick);
 }
 function begin(){
  // Avoid multiple simultaneous map players.
  for(const [other,player] of routePlayers)if(other!==id)player.pause();
  if(elapsed>=playDuration())elapsed=0;
  playing=true;last=null;update();frame=requestAnimationFrame(tick);
 }
 if(play&&canPlay){
  play.addEventListener('click',()=>playing?pause():begin());
  reset.addEventListener('click',()=>{pause();elapsed=0;update();});
  seek.addEventListener('input',()=>{const value=Number(seek.value);pause();elapsed=Math.min(playDuration(),Math.max(0,value));update();});
  returns.forEach(btn=>btn.addEventListener('click',()=>{const truck=Number(btn.dataset.returnTruck);if(!tracks.some(v=>Number(v.rt.truck)===truck))return;pause();selectedTruck=truck;elapsed=0;begin();}));
  all?.addEventListener('click',()=>{pause();selectedTruck=null;elapsed=0;begin();});
  details.addEventListener('toggle',()=>{if(!details.open)pause();});
 }
 routePlayers.set(id,{key,pause});
 update();
}
function renderPlanChart(){
  const c=activeCase();if(!c)return;const picked=selectedPlan(c);if(!picked)return;
  const rounds=usedRounds(picked),demand=c.config.demand;
  renderDeliveryBars('r32-bar-chart','r32-bar-legend',picked,demand,c.config.targets,confirmed.slice(0,1),1,c.config.initialStock);
  const total=Number(picked.total)||0;
  $('r32-bars-summary').textContent=`計画${picked.id} ｜ ${rounds.map(r=>`第${r}回 ${roundQuantities(picked,r).reduce((a,b)=>a+b,0)}箱`).join(' ・ ')} ｜ 全配送 ${total}箱`;
  $('r32-round-details').innerHTML=rounds.map(round=>{const routes=roundRoutes(picked,round),qty=routes.reduce((a,v)=>a+Number(v.total),0),names=destinations(routes);return `<tr><td>第${round}回</td><td>${qty}箱</td><td>${routes.length}台</td><td>${fmt(picked.roundTimes[round-1]||0)}分</td><td>${names}</td></tr>`;}).join('')+`<tr><th>全配送</th><th>${total}箱</th><th>${rounds.reduce((a,r)=>a+roundRoutes(picked,r).length,0)}台</th><th>${fmt(picked.f2)}分</th><th>${new Set((picked.routes||[]).flatMap(rt=>rt.stops.map(st=>st.id))).size}か所</th></tr>`;
  renderRouteMaps('r47-route-first',confirmed[0]?.routes||roundRoutes(picked,1),1,confirmed[0]?.travel||DEFAULT_TRAVEL,!!confirmed.length);
}
function compactFinalCharts(){
  const colors=['#a9b1b7','#4c78d4','#59a14f','#f2c84b'], demand=policy.demand, initial=policy.initialStock, targets=policy.targets;
  const maxPct=Math.max(100,Math.ceil(Math.max(...securedQty().map((q,i)=>100*q/demand[i]))/25)*25);
  const W=344,H=268,L=42,R=12,T=24,B=43,plotW=W-L-R,plotH=H-T-B,groupW=plotW/6;
  const Y=p=>T+plotH-p/maxPct*plotH;
  const fmtRate=p=>p>=1000?fmt(p,0):fmt(p,1);
  $('r45-final-legend').innerHTML=(initial.some(q=>q>0)?'<span><i style="background:#a9b1b7"></i>初期備蓄量</span>':'')+confirmed.map(r=>`<span><i style="background:${colors[r.round]}"></i>第${r.round}回</span>`).join('')+'<span><i class="r32-target-key"></i>目標配分率</span>';
  $('r45-final-charts').style.setProperty('--actual-rounds',String(Math.max(1,confirmed.length)));
  $('r45-final-charts').innerHTML=confirmed.map(current=>{
    const round=current.round,history=confirmed.filter(r=>r.round<=round);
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
    return `<figure><figcaption>第${round}回終了時<span>配送量 ${totalQty(current.qty)}箱・${fmt(current.minutes)}分</span></figcaption>${svg}</figure>`;
  }).join('');
}
function renderFinalResults(){
  const table=$('r43-final-results'), done=deliveryDone()&&!!policy;
  table.hidden=!done;
  const actions=$(done?'r45-final-actions':'r45-live-actions');
  if($('r37-reset').parentElement!==actions)actions.appendChild($('r37-reset'));
  if(!done){
    $('r45-final-legend').innerHTML='';$('r45-final-charts').innerHTML='';
    $('r43-final-rows').innerHTML='';
    $('r43-final-totals').innerHTML='';
    $('r60-final-context').hidden=true;$('r60-final-context').textContent='';
    $('r60-excess-note').hidden=true;$('r60-excess-note').textContent='';
    return;
  }
  // Use confirmed quantities only, not the original or latest proposed plan.
  const totals=confirmedQty(), secured=securedQty(), demand=policy.demand, targets=policy.targets, initial=policy.initialStock;
  const rounds=[...confirmed];
  // Display-only, integer target requirement. It does not constrain Rev32.
  const quota=demand.map((d,i)=>Math.ceil(d*targets[i]/100-1e-9));
  const below=secured.filter((v,i)=>v<quota[i]).length;
  const excess=secured.map((v,i)=>Math.max(0,v-quota[i]));
  const highlight=verifying()&&below>0;
  const context=$('r60-final-context'), note=$('r60-excess-note');
  context.hidden=!verifying();
  context.textContent=verifying()?activePreset().label+' ｜ 拠点在庫 '+policy.depotStock+'箱 ｜ 車両 '+policy.initialFleet+'台 × '+policy.capacity+'箱 ｜ 追加補給 '+rounds.slice(0,-1).map(r=>r.replenishment||0).join('箱・')+'箱 ｜ 全回 '+priorityLabel(activePreset().priority):'';
  const over=excess.map((e,i)=>e>0?'避難所'+(i+1)+'（目標達成に必要 '+quota[i]+'箱・最終確保 '+secured[i]+'箱・超過 '+e+'箱）':null).filter(Boolean);
  note.hidden=!(highlight&&over.length);
  // Check the confirmed history: a shelter was already above its integer target
  // before the round, received more, and other shelters remained below target.
  // This is ONLY display/audit, never a planning constraint.
  let before=[...initial];const repeats=[];
  for(const r of rounds){
    const after=before.map((v,i)=>v+r.qty[i]);
    for(let i=0;i<demand.length;i++){
      const otherBelow=after.filter((v,j)=>i!==j&&v<quota[j]).length;
      if(r.round>1&&before[i]>quota[i]&&r.qty[i]>0&&otherBelow){
        repeats.push('第'+r.round+'回：避難所'+(i+1)+'は目標'+fmt(targets[i])+'%に対し、既に'+fmt(100*before[i]/demand[i])+'% → さらに'+r.qty[i]+'箱を配送し'+fmt(100*after[i]/demand[i])+'%（他の目標未達 '+otherBelow+'か所）');
      }
    }
    before=after;
  }
  note.hidden=!(highlight&&over.length)||!verifying();
  note.textContent=note.hidden?'':repeats.length?repeats.join(' ／ ')+'。'+over.join('、'):'目標未達が'+below+'か所残る中、'+over.join('、')+'に目標達成に必要な箱数を超える配送が発生';
  $('r43-final-head').innerHTML='<th scope="col">避難所</th><th scope="col">必要量<br>（箱）</th><th scope="col">初期備蓄量<br>（箱）</th>'+rounds.map(r=>`<th scope="col" class="r41-fixed-col">第${r.round}回<br>（箱）</th>`).join('')+'<th scope="col">累計配送量<br>（箱）</th><th scope="col">最終確保量<br>（箱）</th><th scope="col">目標<br>配分率</th><th scope="col">最終<br>供給率</th>';
  $('r43-final-rows').innerHTML=demand.map((d,i)=>`<tr${highlight&&excess[i]>0?' class="r60-excess-row"':''}><th scope="row">避難所${i+1}</th><td>${fmt(d,0)}</td><td>${fmt(initial[i],0)}</td>${rounds.map(r=>`<td>${r?fmt(r.qty[i],0):'—'}</td>`).join('')}<td>${fmt(totals[i],0)}</td><td>${fmt(secured[i],0)}</td><td>${fmt(targets[i])}%</td><td>${fmt(100*secured[i]/d)}%</td></tr>`).join('');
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
  $('r32-replan-preview').textContent=replanBusy?'計算中…':done?'再配分を計算':rollingPicked?'再計算':n>0&&stockBefore()===0&&Number($('r32-replenishment').value)===0?'配送を終了':`第${next}回の再配分を計算`;
  $('r32-replan-preview').setAttribute('aria-busy',String(replanBusy));
  $('r41-result-title').textContent=done?`第${n}回配送確定結果`:`第${next}回配送計画`;
  $('r41-plot-title').textContent=next===2?'第2・3回の配送候補':'第3回の配送候補';
  $('r41-bar-title').textContent=done?'全配送の累積供給率':`第${next}回以降の避難所別配送計画（累積）`;
  $('r37-history').innerHTML=confirmed.map(r=>`<div>第${r.round}回 確定 ｜ 計画${r.planId} ｜ ${totalQty(r.qty)}箱 ｜ ${fmt(r.minutes)}分${r.replenishment!=null?` ｜ 次回への追加補給 ${r.replenishment}箱`:''}</div>`).join('');
  $('r32-replan-metrics').innerHTML=[['累積確定配送量',`${totalQty(confirmedQty())}箱`],['残存在庫',`${stockBefore()}箱`],['車両数',`${fleetBefore()}台`],['残り配送回数',`${done?0:3-n}回`]].map(([k,v])=>`<div><span>${k}</span><strong>${v}</strong></div>`).join('');
  $('r37-replan-controls').hidden=done; $('r47-rolling-help').hidden=done;
  ['r32-replenishment','r32-next-priority'].forEach(id=>$(id).disabled=verifying()||replanBusy||settling||done);
  $('r32-replan-preview').disabled=settling||replanBusy||!n||done;
  $('r37-confirm-next').hidden=done;
  $('r37-confirm-next').textContent=`第${next}回配送確定`;
  $('r37-confirm-next').disabled=settling||replanBusy||!rollingPicked||!usedRounds(rollingPicked).includes(next);
  const locked=!!n||busy||settling;
  root.querySelectorAll('.r32-setting-panel input,.r32-setting-panel button,#r32-delta button,#r32-priority button').forEach(el=>el.disabled=locked||verifying());
  $('r32-recalculate').disabled=locked;
  $('r60-case-options').querySelectorAll('button').forEach(el=>el.disabled=busy||replanBusy||settling);
}
function render(){
  renderPresetSelection();
  $('r62-shelter-count').textContent=state.demand.length+'か所';
  $('r62-depot-stock').textContent=state.depotStock+'箱';
  $('r62-fleet').textContent=state.initialFleet+'台';
  $('r62-capacity').textContent='積載容量：'+state.capacity+'箱／台';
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
  const body={gamma:[...state.gamma],targets,demand:[...state.demand],initialStock:[...state.initialStock],delta:state.delta,sigma:state.sigma,depotStock:state.depotStock,initialFleet:state.initialFleet,capacity:state.capacity,keep:state.keep,allocationPolicy:ALLOCATION_POLICY,adoptAspiration:state.adoptAspiration,strictRepresentative:true};
  invalidateInitial();busy=true;$('r32-recalculate').disabled=true;render();
  try{
    const result=await runJob('/api/rev32-example-recalculate',body,'initial',message=>{$('r32-calc-message').textContent=message;});
    if(!result?.front?.length)throw Error('計算結果を取得できませんでした');
    if(inputSignature()!==signature){calculationError='条件が変更されました もう一度計算してください';return;}
    customCase={config:{gamma:body.gamma,demand:body.demand,initialStock:body.initialStock,stock:body.depotStock,depotStock:body.depotStock,initialFleet:body.initialFleet,capacity:body.capacity,keep:body.keep,allocationPolicy:body.allocationPolicy,target:result.targets[0],targets:result.targets.map(v=>100*v),
        delta:result.delta,sigmaStop:body.sigma},result};
    customSignature=signature;
    state.manualPlanId=null;
  }catch(err){calculationError=err.message||'再計算に失敗しました';}
  finally{busy=false;$('r32-recalculate').disabled=false;render();}
}
$('r32-recalculate').addEventListener('click',recalculate);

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
  const btn=e.target.closest('button[data-value]'); if(!btn||verifying()||busy||settling||confirmed.length)return;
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
  settling=true;for(const player of routePlayers.values())player.pause();renderReplan();
  try{
    $('r37-initial-lock').textContent='';
    policy={...c.config,demand:[...c.config.demand],initialStock:[...c.config.initialStock],targets:[...c.config.targets],gamma:[...c.config.gamma],travel:DEFAULT_TRAVEL,delta:c.config.delta};
    const r=await settlePlan(p,1,policy,policy.depotStock,policy.initialFleet);
    state.manualPlanId=p.id;confirmed.push(r);resetReplenishment();$('r32-next-priority').value=state.priority;render();await refreshSummary();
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
  const add=verifying()?scheduledReplenishment():Number($('r32-replenishment').value),extra=0,
    priority=verifying()?activePreset().priority:$('r32-next-priority').value;
  const note=$('r32-replan-note');
  if($('r32-replenishment').value.trim()===''||!Number.isInteger(add)||add<0||add>1000){note.textContent='追加補給量は0～1000箱の整数で入力してください';return;}
  const through=confirmed.length;
  const observed=currentObservation();const body={...observed,throughRound:through,replenishment:add,additionalVehicles:extra,received:securedQty(),history:confirmed.map(r=>({...r})),priority};
  rollingPicked=null;rollingResult=null;rollingInput=null;clearRouteMap('r47-route-next');
  $('r39-ex-post').hidden=true;
  $('r32-replan-result').hidden=true;$('r32-replan-plot-popup').hidden=true;
  replanBusy=true;renderReplan();$('r37-reset').disabled=true;
  
  note.textContent='計算中…';
  try{
    const result=await runJob('/api/rev32-example-replan',body,'rolling',message=>{note.textContent=message;});
    if(result.stopped){
      showSummary(result.summary);
      if(result.meta.stopReason==='no_active'||result.meta.stopReason==='stock_exhausted'){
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
  settling=true;for(const player of routePlayers.values())player.pause();renderReplan();
  try{
    const r=await settlePlan(rollingPicked,confirmed.length+1,rollingInput.policy,stockBefore()+rollingInput.add,fleetBefore()+rollingInput.extra);
    Object.assign(confirmed[confirmed.length-1],{replenishment:rollingInput.add,additionalVehicles:rollingInput.extra});
    policy=rollingInput.policy;confirmed.push(r);
    if(confirmed.length===2){
      const [first,second]=confirmed;
      renderDeliveryBars('r37-stage2-chart','r37-stage2-legend',{routes:[]},policy.demand,policy.targets,confirmed.slice(0,2),null,policy.initialStock);
      $('r41-stage2-summary').textContent=`計画${second.planId} ｜ 第2回 ${totalQty(second.qty)}箱・${fmt(second.minutes)}分 ｜ 累積 ${totalQty(confirmedQty())}箱 ｜ 残存在庫 ${stockBefore()}箱`;
      $('r41-stage2-rows').innerHTML=summaryRows({routes:[]},confirmed.slice(0,2));
      renderRouteMaps('r47-route-second',second.routes,2,second.travel,true);
      $('r32-replan-result').hidden=true;$('r39-ex-post').hidden=true;clearRouteMap('r47-route-next');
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
for(const id of ['r32-replenishment','r32-next-priority'])$(id).addEventListener('change',invalidateRolling);
$('r37-reset').addEventListener('click',()=>{if(busy||replanBusy||settling)return;resetScenario();render();});
$('r60-case-options').addEventListener('click',e=>{
  const btn=e.target.closest('button[data-case]');if(btn)loadPreset(btn.dataset.case);
});
renderSupplyInputs();renderEditableGrids();resetReplenishment();render();
})();
