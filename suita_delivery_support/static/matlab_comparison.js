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
let busy=false,replanBusy=false;
let confirmed=[], rollingResult=null, rollingPicked=null, rollingInput=null;
const totalQty=qty=>qty.reduce((a,b)=>a+b,0);
const confirmedQty=()=>Array.from({length:6},(_,i)=>confirmed.reduce((a,r)=>a+r.qty[i],0));
const stockBefore=()=>40+confirmed.reduce((a,r)=>a+(r.replenishment||0)-totalQty(r.qty),0);
const fleetBefore=()=>2+confirmed.reduce((a,r)=>a+(r.additionalVehicles||0),0);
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
function buildScatterPlot(c,picked,plotId='r32-plot',priority=state.priority,onPick=null){
  const plot=$(plotId);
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
  const recommended=priority==='time' ? byTime : priority==='urgency'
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
function renderDeliveryBars(svgId,legendId,plan,demand,targets,fixed=[]){
  const svg=$(svgId), colors=['#4c78d4','#59a14f','#f2c84b'];
  const fixedRounds=new Set(fixed.map(r=>r.round));
  const series=[...fixed.map(r=>({round:r.round,qty:r.qty,fixed:true})),...usedRounds(plan).filter(r=>!fixedRounds.has(r)).map(r=>({round:r,qty:roundQuantities(plan,r),fixed:false}))].sort((a,b)=>a.round-b.round);
  series.forEach(v=>{v.color=colors[(v.round-1)%colors.length];v.label=`第${v.round}回${v.fixed?'（確定）':''}`;});
  $(legendId).innerHTML=series.map(v=>`<span><i style="background:${v.color}"></i>${v.label}</span>`).join('')+(fixed.length?'<span><i class="r37-hatch"></i>確定済み</span>':'')+'<span><i class="r32-target-key"></i>目標配分率</span>';
  const W=1020,H=500,L=86,R=26,T=40,B=78,chartW=W-L-R,chartH=H-T-B,groupW=chartW/6,barW=groupW*.49;
  const pattern=svgId+'-fixed';
  let s=`<defs><pattern id="${pattern}" width="9" height="9" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V9" stroke="#222" stroke-width="2.5"/></pattern></defs><rect width="${W}" height="${H}" fill="#fff"/>`;
  for(const v of [0,25,50,75,100]){const y=T+chartH-v/100*chartH;s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#d8dfe3"/><text x="${L-10}" y="${y+6}" text-anchor="end" font-size="18">${v}%</text>`;}
  s+=`<path d="M${L} ${T}V${H-B}H${W-R}" fill="none" stroke="#222" stroke-width="2"/><text x="22" y="${(T+H-B)/2}" text-anchor="middle" font-size="20" transform="rotate(-90 22 ${(T+H-B)/2})">累積配送率（%）</text>`;
  for(let i=0;i<6;i++){
    const center=L+groupW*(i+.5),x=center-barW/2;let cum=0;
    series.forEach(v=>{const q=v.qty[i];if(!q)return;const pct=100*q/demand[i],h=pct/100*chartH;cum+=q;const y=T+chartH-cum/demand[i]*chartH;
      s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="${v.color}" stroke="#333"><title>避難所${i+1} ${v.label}：${q}箱（累計${cum}箱）</title></rect>`;
      if(v.fixed)s+=`<rect x="${x}" y="${y}" width="${barW}" height="${h}" fill="url(#${pattern})" pointer-events="none"/>`;
      if(h>=24)s+=`<text x="${center}" y="${y+h/2+6}" font-size="16" text-anchor="middle" fill="#111" stroke="white" stroke-width="3" paint-order="stroke">${q}箱</text>`;
    });
    s+=`<text x="${center}" y="${T+chartH-cum/demand[i]*chartH-8}" font-size="18" text-anchor="middle">${fmt(100*cum/demand[i],1)}%</text><text x="${center}" y="${H-B+32}" font-size="18" text-anchor="middle">避難所${i+1}</text>`;
  }
  const goalY=v=>T+chartH-Number(v)/100*chartH;
  if(targets.every(v=>same(v,targets[0]))){const y=goalY(targets[0]);s+=`<line x1="${L}" y1="${y}" x2="${W-R}" y2="${y}" stroke="#b33d3c" stroke-width="3"/>`;}
  else targets.forEach((v,i)=>{const cx=L+groupW*(i+.5),y=goalY(v);s+=`<line x1="${cx-groupW*.4}" y1="${y}" x2="${cx+groupW*.4}" y2="${y}" stroke="#b33d3c" stroke-width="3"/>`;});
  svg.innerHTML=s;
}
function renderPlanChart(){
  const c=activeCase();if(!c)return;const picked=selectedPlan(c);if(!picked)return;
  const rounds=usedRounds(picked),demand=c.config.demand||[30,20,10,10,10,10];
  renderDeliveryBars('r32-bar-chart','r32-bar-legend',picked,demand,activeTargets(),confirmed.slice(0,1));
  const total=Number(picked.total)||0;
  $('r32-bars-summary').textContent=`計画${picked.id} ｜ ${rounds.map(r=>`第${r}回 ${roundQuantities(picked,r).reduce((a,b)=>a+b,0)}箱`).join(' ・ ')} ｜ 全配送 ${total}箱`;
  $('r32-round-details').innerHTML=rounds.map(round=>{const routes=roundRoutes(picked,round),qty=routes.reduce((a,v)=>a+Number(v.total),0),names=[...new Set(routes.flatMap(rt=>rt.stops.map(st=>`避難所${st.id}`)))].join('、');return `<tr><td>第${round}回</td><td>${qty}箱</td><td>${routes.length}台</td><td>${fmt(picked.roundTimes[round-1]||0)}分</td><td>${names}</td></tr>`;}).join('')+`<tr><th>全配送</th><th>${total}箱</th><th>${rounds.reduce((a,r)=>a+roundRoutes(picked,r).length,0)}台（延べ）</th><th>${fmt(picked.f2)}分</th><th>${new Set((picked.routes||[]).flatMap(rt=>rt.stops.map(st=>st.id))).size}か所</th></tr>`;
}
function renderReplan(){
  const n=confirmed.length, done=n===3, next=n+1;
  $('r37-rolling').hidden=!n;
  $('r37-confirm-first').disabled=!!n||busy;
  $('r37-confirm-first').textContent=n?'第1回配送確定済み':'第1回配送確定';
  $('r37-initial-lock').textContent=n?'第1回配送を確定しました（斜線部分）':'';
  $('r37-stage-title').textContent=done?'第3回配送確定済み':`第${next}回配送計画`;
  $('r37-history').innerHTML=confirmed.map(r=>`<div>第${r.round}回 確定 ｜ 計画${r.planId} ｜ ${totalQty(r.qty)}箱 ｜ ${fmt(r.minutes)}分${r.replenishment!=null?` ｜ 次回への追加補給 ${r.replenishment}箱・追加車両 ${r.additionalVehicles}台`:''}</div>`).join('');
  $('r32-replan-metrics').innerHTML=[['累積確定配送量',`${totalQty(confirmedQty())}箱`],['残存在庫',`${stockBefore()}箱`],['車両数',`${fleetBefore()}台`],['残り配送回数',`${3-n}回`]].map(([k,v])=>`<div><span>${k}</span><strong>${v}</strong></div>`).join('');
  $('r37-replan-controls').hidden=done;
  $('r37-add-vehicles').max=String(Math.max(0,10-fleetBefore()));
  $('r32-replan-preview').disabled=replanBusy||!n||done;
  $('r37-confirm-next').hidden=done;
  $('r37-confirm-next').textContent=`第${next}回配送確定`;
  $('r37-confirm-next').disabled=replanBusy||!rollingPicked||!usedRounds(rollingPicked).includes(next);
  root.querySelectorAll('.r32-setting-panel input,.r32-setting-panel button,#r32-delta button,#r32-recalculate,#r32-priority button').forEach(el=>el.disabled=!!n||busy);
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
  document.querySelectorAll('[data-r32-result]').forEach(node=>{node.hidden=!c||(node.id==='r37-rolling'&&!confirmed.length);});
  const hint=$('r32-calc-message');
  $('r32-recalculate').hidden=false;
  hint.textContent=busy?'計算中…':calculationError||(c?(c===customCase?(c.result.fullFront?'新規計算：全非劣目的点を確認':'新規計算：確認済みの候補（全非劣解は未証明）'):'Rev32の保存済み参照結果'):'変更した条件は未計算です');
  if(!c)return;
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
  if(targets.some(v=>!Number.isFinite(v)||v<0||v>95)||state.gamma.some(v=>!Number.isFinite(v)||v<1||v>10)){
    $('r32-calc-message').textContent='目標配分率と緊急度の入力値を確認してください';return;
  }
  const signature=inputSignature();
  const body={gamma:state.gamma,targets,delta:state.delta,sigma:state.sigma};
  calculationError='';busy=true;$('r32-recalculate').disabled=true;render();
  try{
    const response=await fetch('/api/rev32-example-recalculate',{
      method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)
    });
    const res=await response.json();
    if(!response.ok||!res.jobId)throw Error(res.error||'計算を開始できませんでした');
    let result=null;
    while(true){
      await new Promise(done=>setTimeout(done,1150));
      const polled=await fetch('/api/p2-job/'+encodeURIComponent(res.jobId));
      const job=await polled.json();
      if(!polled.ok)throw Error(job.error||'計算結果を取得できませんでした');
      if(job.status==='error')throw Error(job.error||'配送計画の計算が終了しました');
      if(job.status==='done'){result=job.result;break;}
      if(job.status!=='working')throw Error('計算状態を確認できません');
    }
    if(!result)throw Error('計算結果を取得できませんでした');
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

const replanButton=$('r32-replan-preview');
function clearReplan(){
  if(confirmed.length)return;
  $('r32-replan-result').hidden=true;
  $('r32-replan-plot-popup').hidden=true;
  $('r32-replan-note').textContent='';
}
function makeRecord(plan,round){
  const qty=roundQuantities(plan,round);
  if(!totalQty(qty))return null;
  return {round,qty,planId:plan.id,minutes:Math.max(0,...roundRoutes(plan,round).map(rt=>Number(rt.minutes)))};
}
$('r37-confirm-first').addEventListener('click',()=>{
  if(confirmed.length||busy)return;
  const c=activeCase(),p=c&&selectedPlan(c),r=p&&makeRecord(p,1);
  if(!r)return;
  state.manualPlanId=p.id;confirmed.push(r);render();
  $('r37-rolling').scrollIntoView({behavior:'smooth',block:'start'});
});
function showReplanPlan(plan,locked=false){
  if(!rollingResult)return;
  rollingPicked=plan;
  const demand=activeCase().config.demand||[30,20,10,10,10,10];
  const fixed=confirmed, fixedSet=new Set(fixed.map(r=>r.round));
  const pending={...plan,routes:(plan.routes||[]).filter(rt=>!fixedSet.has(Number(rt.round)))};
  const already=confirmedQty();
  const added=Array.from({length:6},(_,i)=>usedRounds(pending).reduce((a,r)=>a+roundQuantities(pending,r)[i],0));
  $('r32-replan-summary').textContent=`計画${plan.id} ｜ 確定済み ${totalQty(already)}箱 ｜ 未確定 ${totalQty(added)}箱 ｜ 累積 ${totalQty(already)+totalQty(added)}箱`;
  renderDeliveryBars('r32-replan-chart','r32-replan-legend',pending,demand,activeTargets(),fixed);
  $('r32-replan-rows').innerHTML=already.map((q,i)=>`<tr><td>避難所${i+1}</td><td>${q}</td><td>${added[i]}</td><td>${q+added[i]}</td></tr>`).join('');
  $('r32-replan-routes').innerHTML=(pending.routes||[]).filter(rt=>Number(rt.total)>0).map(rt=>`<tr><td>第${rt.round}回</td><td>${rt.truck}号車</td><td>${rt.total}箱</td><td>${fmt(rt.minutes)}分</td><td>${rt.stops.map(stop=>`避難所${stop.id}：${stop.qty}箱`).join(' / ')}</td></tr>`).join('')||'<tr><td colspan="5">未確定配送なし</td></tr>';
  const front=rollingResult.front?.length?rollingResult.front:[rollingResult.plan];
  buildScatterPlot({result:{front}},plan,'r32-replan-plot',rollingInput.priority,p=>{if(!locked&&!replanBusy)showReplanPlan(p);});
  $('r32-replan-result').hidden=false;
  renderReplan();
}
async function executeReplan(){
  if(replanBusy||!confirmed.length||confirmed.length>=3)return;
  const add=Number($('r32-replenishment').value),extra=Number($('r37-add-vehicles').value),priority=$('r32-next-priority').value;
  const note=$('r32-replan-note');
  if(!Number.isInteger(add)||add<0||add>1000||!Number.isInteger(extra)||extra<0||extra+fleetBefore()>10){note.textContent='追加補給量・追加車両数を確認してください（車両合計10台まで）';return;}
  const through=confirmed.length;
  const body={gamma:state.gamma.map(Number),targets:activeTargets(),delta:state.delta,throughRound:through,replenishment:add,additionalVehicles:extra,received:confirmedQty(),history:confirmed.map(r=>({...r})),priority};
  rollingPicked=null;rollingResult=null;rollingInput=null;
  $('r32-replan-result').hidden=true;$('r32-replan-plot-popup').hidden=true;
  replanBusy=true;renderReplan();$('r37-reset').disabled=true;
  ['r32-replenishment','r37-add-vehicles','r32-next-priority'].forEach(id=>$(id).disabled=true);
  note.textContent='計算中…';
  try{
    const started=await fetch('/api/rev32-example-replan',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    const queued=await started.json();if(!started.ok||!queued.jobId)throw Error(queued.error||'計算を開始できませんでした');
    let result;
    while(true){await new Promise(done=>setTimeout(done,950));const response=await fetch('/api/p2-job/'+encodeURIComponent(queued.jobId));const job=await response.json();if(!response.ok||job.status==='error')throw Error(job.error||'再配分計算に失敗しました');if(job.status==='done'){result=job.result;break;}if(job.status!=='working')throw Error('計算状態を確認できません');}
    if(!result?.plan)throw Error('計算結果が得られませんでした');
    rollingResult=result;rollingInput={add,extra,priority};showReplanPlan(result.plan);note.textContent='';
  }catch(error){note.textContent=`再配分の計算未完了：${error.message||'計算エラー'}`;}
  finally{replanBusy=false;$('r37-reset').disabled=false;['r32-replenishment','r37-add-vehicles','r32-next-priority'].forEach(id=>$(id).disabled=false);renderReplan();}
}
replanButton.addEventListener('click',executeReplan);
$('r37-confirm-next').addEventListener('click',()=>{
  if(replanBusy||!rollingPicked||!rollingInput||confirmed.length>=3)return;
  const r=makeRecord(rollingPicked,confirmed.length+1);if(!r)return;
  // Supply and fleet additions take effect exactly once, before the confirmed trip.
  Object.assign(confirmed[confirmed.length-1],{replenishment:rollingInput.add,additionalVehicles:rollingInput.extra});
  confirmed.push(r);
  if(confirmed.length===2){$('r37-stage2-history').hidden=false;renderDeliveryBars('r37-stage2-chart','r37-stage2-legend',rollingPicked,activeCase().config.demand,activeTargets(),confirmed);}
  showReplanPlan(rollingPicked,true);rollingPicked=null;
  $('r32-replan-plot-popup').hidden=true;
  $('r32-replenishment').value='0';$('r37-add-vehicles').value='0';
  $('r32-replan-note').textContent=confirmed.length===3?'第3回配送まで確定しました':`第${confirmed.length}回配送を確定しました 次回の条件を入力してください`;
  renderReplan();
});
['r32-replenishment','r37-add-vehicles','r32-next-priority'].forEach(id=>$(id).addEventListener('change',()=>{
  if(rollingPicked&&!replanBusy){rollingPicked=null;rollingResult=null;rollingInput=null;$('r32-replan-result').hidden=true;renderReplan();}
}));
$('r37-reset').addEventListener('click',()=>{if(replanBusy)return;confirmed=[];rollingResult=null;rollingPicked=null;rollingInput=null;$('r37-stage2-history').hidden=true;state.manualPlanId=null;$('r32-replenishment').value='15';$('r37-add-vehicles').value='0';clearReplan();render();});
renderEditableGrids();render();
})();
