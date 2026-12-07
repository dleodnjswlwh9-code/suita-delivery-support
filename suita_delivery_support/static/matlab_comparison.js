(()=>{
'use strict';
const root=document.getElementById('matlab-comparison');if(!root)return;
const cases=JSON.parse(document.getElementById('mc-data').textContent);
const $=id=>document.getElementById(id);
const n=(x,d=2)=>Number(x).toLocaleString('ja-JP',{maximumFractionDigits:d});
const state={gamma:'vary',delta:.02,sigma:5,priority:'time',manual:null,round:1};
const cfgGamma=c=>c.config.gamma.every(x=>x===1)?'uniform':'vary';
const close=(a,b)=>Math.abs(Number(a)-Number(b))<1e-8;
const by=(s)=>cases.find(c=>close(c.config.delta,s.delta)&&c.config.sigmaStop===s.sigma&&cfgGamma(c)===s.gamma);
const frontFor=(gamma,delta,sigma=state.sigma)=>by({gamma,delta,sigma});
const caseList=()=>[0,.02,.07].flatMap(delta=>['uniform','vary'].map(gamma=>({gamma,delta,sigma:state.sigma})));
const scenarioNo=(s)=>[0,.02,.07].findIndex(d=>close(d,s.delta))*2+(s.gamma==='vary'?2:1);
const chosenPlan=(c,rule=state.priority)=>{
 const f=c.result.front;if(!f.length)return null;
 const sorted=[...f].sort((a,b)=>a.f2-b.f2||a.f3-b.f3);
 if(rule==='time')return sorted[0];
 if(rule==='urgency')return [...f].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
 return [...f].filter(p=>p.f2<=sorted[0].f2+15+1e-7).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
};
const switchOn=(id,val)=>$(id).querySelectorAll('button[data-value]').forEach(x=>{const same=x.dataset.value===String(val);x.classList.toggle('on',same);x.setAttribute('aria-pressed',String(same))});
function drawScenarioCards(){
 const target=$('r32-scenarios');target.textContent='';
 caseList().forEach(s=>{
 const c=by(s);if(!c)return;
 const btn=document.createElement('button');btn.type='button';btn.className='r32-scenario'+(scenarioNo(s)===scenarioNo(state)?' on':'');
 btn.innerHTML=`<b>案${scenarioNo(s)}</b><span>${s.gamma==='vary'?'避難所別':'一律'}<small>Δ=${n(s.delta,2)}</small></span>`;
 btn.setAttribute('aria-pressed',String(scenarioNo(s)===scenarioNo(state)));
 btn.addEventListener('click',()=>{Object.assign(state,{gamma:s.gamma,delta:s.delta,manual:null,round:1});render()});target.append(btn)
 });
}
function drawChart(c,selected,recommended){
 const f=c.result.front;
 // Calculate drawing coordinates in screen pixels. Never force an overflowing SVG.
 const plot=$('r32-plot');
 const width=Math.max(275,Math.min(850,Math.round(plot.parentElement.getBoundingClientRect().width)||560));
 const height=345,left=width<420?54:65,right=width-18,top=43,bottom=288;
 plot.setAttribute('viewBox',`0 0 ${width} ${height}`);
 const minX=Math.min(...f.map(p=>p.f2))-7,maxX=Math.max(...f.map(p=>p.f2))+8;
 const minY=Math.min(...f.map(p=>p.f3))-.12,maxY=Math.max(...f.map(p=>p.f3))+.14;
 const x=v=>left+(v-minX)/(maxX-minX)*(right-left);
 const y=v=>bottom-(v-minY)/(maxY-minY)*(bottom-top);
 const tickCount=width<440?3:5;
 let s=`<title>配送候補の比較グラフ。点を選ぶと輸送経路を表示します。</title>`;
 for(let i=0;i<5;i++){
  const yy=minY+(maxY-minY)*i/4;
  s+=`<line x1="${left}" x2="${right}" y1="${y(yy)}" y2="${y(yy)}" stroke="#a3adb6" stroke-width="1"/><text x="${left-8}" y="${y(yy)+5}" text-anchor="end" font-size="15" fill="#000000">${n(yy,2)}</text>`;
 }
 for(let i=0;i<tickCount;i++){
  const xx=minX+(maxX-minX)*i/(tickCount-1);
  s+=`<text x="${x(xx)}" y="311" text-anchor="middle" font-size="15" fill="#000000">${n(xx,0)}</text>`;
 }
 // Both axes have EXACTLY the same opaque pure-black color and stroke width.
 s+=`<path d="M${left} ${top}V${bottom}H${right}" stroke="#202b35" stroke-width="2" fill="none"/>`;
 s+=`<text x="${width/2}" y="336" text-anchor="middle" font-size="17" font-weight="700" fill="#000000">配送時間 F2（分）</text>`;
 s+=`<text x="${left-4}" y="25" font-size="17" font-weight="700" fill="#000000">途中不足度 F3</text>`;
 const points=[...f].sort((a,b)=>a.f2-b.f2||a.f3-b.f3);
 for(const p of points){
  const active=p.id===selected.id,rec=p.id===recommended.id;
  s+=`<g data-plan="${p.id}" role="button" tabindex="0" aria-label="計画${p.id}: ${n(p.f2,1)}分、途中不足度${n(p.f3,3)}"><circle cx="${x(p.f2)}" cy="${y(p.f3)}" r="${active?9:7}" fill="${active?'#e27b5f':'#5998b4'}" stroke="${active||rec?'#173d53':'#ffffff'}" stroke-width="${active||rec?2.2:1.6}"/><text x="${x(p.f2)}" y="${y(p.f3)-13}" text-anchor="middle" font-size="${width<390?14:16}" font-weight="750" fill="#000000">${p.id}</text></g>`;
 }
 plot.innerHTML=s;
 plot.querySelectorAll('[data-plan]').forEach(el=>{
  const run=()=>{state.manual=Number(el.dataset.plan);state.round=1;render()};
  el.addEventListener('click',run);
  el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();run()}});
 });
}
function drawMap(p){
 const coords=[[0,0],[2,1],[5,1],[1,4],[6,4],[2,7],[7,7]];
 const X=v=>52+v*59,Y=v=>255-v*31;
 let content='';
 for(let k=0;k<=7;k++)content+=`<line x1="${X(k)}" y1="25" x2="${X(k)}" y2="265" stroke="#b2bdc6" stroke-width="1"/><line x1="45" y1="${Y(k)}" x2="490" y2="${Y(k)}" stroke="#b2bdc6" stroke-width="1"/>`;
 const routes=p.routes.filter(rt=>rt.round===state.round);
 for(const rt of routes){
 const ids=[0,...rt.stops.map(v=>v.id),0];content+=`<polyline points="${ids.map(i=>coords[i]).map(v=>`${X(v[0])},${Y(v[1])}`).join(' ')}" fill="none" stroke="${rt.truck===1?'#c24132':'#216ba0'}" stroke-width="4.1" stroke-linejoin="round" stroke-linecap="round" opacity=".9"/>`;
 }
 coords.forEach((v,i)=>{content+=`<circle cx="${X(v[0])}" cy="${Y(v[1])}" r="${i===0?12:14}" fill="${i===0?'#162b3c':'white'}" stroke="#2c4150" stroke-width="1.8"/><text x="${X(v[0])}" y="${Y(v[1])+5}" fill="${i===0?'white':'#000000'}" font-size="${i===0?15:17}" font-weight="800" text-anchor="middle">${i===0?'拠':i}</text>`});
 $('r32-map').innerHTML=content;
 const list=$('r32-route-list');list.textContent='';for(const rt of routes){const div=document.createElement('div');div.className='r32-route-item';div.innerHTML=`<span class="r32-vehicle-color ${rt.truck===1?'r32-red':'r32-blue'}"></span><b>車両${rt.truck}</b> <span>${n(rt.minutes,1)}分 / ${n(rt.total,0)}箱</span><small>拠点 → ${rt.stops.map(q=>`避難所${q.id}（${q.qty}箱）`).join(' → ')} → 拠点</small>`;list.append(div)}
 if(!routes.length)list.textContent='この回は配送しません。';
 $('r32-route-head').textContent=`第${state.round}回：車両${routes.length}台 / 配送量${routes.reduce((sum,rt)=>sum+rt.total,0)}箱 / 配送完了時間${n(p.roundTimes[state.round-1],1)}分`;
 root.querySelectorAll('.r32-roundtabs button[data-round]').forEach(btn=>{const current=Number(btn.dataset.round)===state.round;btn.classList.toggle('on',current);btn.setAttribute('aria-pressed',String(current))});
}
function roundRoutes(p,round=state.round){return p.routes.filter(rt=>rt.round===round)}
function roundQuantities(p,round=state.round){
 const qty=Array(6).fill(0);
 roundRoutes(p,round).forEach(rt=>rt.stops.forEach(stop=>{if(stop.id>=1&&stop.id<=6)qty[stop.id-1]+=stop.qty}));
 return qty;
}
function activeRoundCount(p){return [1,2,3].filter(r=>roundRoutes(p,r).length).length}
function drawBarChart(p){
 const round=state.round,qty=roundQuantities(p,round);
 const total=qty.reduce((a,b)=>a+b,0),vehicles=roundRoutes(p,round).length;
 // Same Y scale in rounds 1, 2, and 3 for the currently selected plan.
 const allMax=Math.max(...[1,2,3].flatMap(r=>roundQuantities(p,r)));
 const yMax=Math.max(5,Math.ceil(allMax/5)*5);
 $('r32-bars-plan').textContent=`計画${p.id}`;
 $('r32-bars-summary').textContent=`第${round}回：${vehicles}台  /  ${total}箱  /  ${n(p.roundTimes[round-1],1)}分`;
 $('r32-bar-chart').setAttribute('aria-label',`計画${p.id}、第${round}回、避難所1から6への配送量：${qty.map((v,i)=>`避難所${i+1} ${v}箱`).join('、')}`);
 $('r32-bar-chart').innerHTML=`<div class="r32-y-ticks" aria-hidden="true"><span>${yMax}箱</span><span>${n(yMax/2,1)}</span><span>0</span></div><div class="r32-bar-grid">${qty.map((v,i)=>{const pct=(100*v/yMax);return `<div class="r32-bar-column"><div class="r32-bar-track" title="避難所${i+1}：${v}箱"><div class="r32-bar-fill ${v===0?'is-empty':''}" style="height:${pct}%"></div><span class="r32-bar-value" style="bottom:calc(${pct}% + 6px)">${v}箱</span></div><span class="r32-bar-label">避難所<b>${i+1}</b></span></div>`}).join('')}</div>`;
 $('r32-bars-note').textContent='';
}

function drawSummary(c,p){
 $('r32-allocation').innerHTML='<h3>避難所への最終配送量</h3>'+p.allocation.map((q,i)=>`<div class="r32-alloc-row"><span>避難所${i+1}</span><div class="r32-progress"><i style="width:${Math.max(0,Math.min(100,q/c.config.demand[i]*100))}%"></i></div><b>${q} / ${c.config.demand[i]}箱</b></div>`).join('');
}
function drawOperatorSummary(c,p){
 const rounds=[1,2,3].map(round=>{
  const routes=roundRoutes(p,round),quantities=roundQuantities(p,round),total=quantities.reduce((a,v)=>a+v,0);
  const recipients=quantities.map((v,i)=>v>0?`避難所${i+1}：${v}箱`:null).filter(Boolean);
  return {round,total,vehicles:routes.length,minutes:p.roundTimes[round-1],recipients};
 });
 const used=rounds.filter(r=>r.total>0).length;
 const vehicleRuns=rounds.reduce((sum,r)=>sum+r.vehicles,0);
 $('r32-operator-kicker').textContent=`案${scenarioNo(state)}の計画`;
 $('r32-operator-head').textContent=`${p.id}番の結果`;
 $('r32-op-total').textContent=`${p.total}箱`;
 $('r32-op-rounds').textContent=`${used}回`;
 $('r32-op-vehicles').textContent=`${vehicleRuns}台`;
 $('r32-op-f2').textContent=`${n(p.f2,1)}分`;
 $('r32-operator-table').innerHTML=rounds.map(r=>`<tr class="${r.round===state.round?'r32-active-row':''}"><th>第${r.round}回</th><td>${r.total}箱</td><td>${r.vehicles}台</td><td>${n(r.minutes,1)}分</td><td>${r.recipients.length?`<div class="r32-dest-list">${r.recipients.map(x=>`<div>${x}</div>`).join('')}</div>`:'配送なし'}</td></tr>`).join('');
}

function drawCandidateTable(c,p,rec){
 const tbody=$('r32-candidate-table');tbody.textContent='';
 [...c.result.front].sort((a,b)=>a.id-b.id).forEach(plan=>{
  const tr=document.createElement('tr');
  if(plan.id===p.id)tr.classList.add('r32-active-row');
  const badge=plan.id===rec.id?'<span class="r32-recommended">推奨</span>':'';
  tr.innerHTML=`<th data-label="計画">計画${plan.id}${badge}</th><td data-label="配送時間">${n(plan.f2,1)}分</td><td data-label="途中不足度">${n(plan.f3,3)}</td><td data-label="選択"><button type="button" data-plan-row="${plan.id}">表示</button></td>`;
  tbody.append(tr);
 });
 tbody.querySelectorAll('[data-plan-row]').forEach(btn=>btn.addEventListener('click',()=>{state.manual=Number(btn.dataset.planRow);state.round=1;render()}));
}
function drawScenarioTable(){
 const table=$('r32-scenario-table');table.textContent='';
 caseList().forEach(s=>{
 const c=by(s);if(!c)return;
 const a=chosenPlan(c,'time'),b=chosenPlan(c,'urgency');const tr=document.createElement('tr');
 if(scenarioNo(s)===scenarioNo(state))tr.classList.add('r32-active-row');
 tr.innerHTML=`<td data-label="案"><button type="button" data-scenario="${scenarioNo(s)}">案${scenarioNo(s)}</button></td><td data-label="緊急度">${s.gamma==='vary'?'避難所別':'一律'}</td><td data-label="Δ">${n(s.delta,2)}</td><td data-label="候補数">${c.result.front.length}計画</td><td data-label="最短時間">${n(a.f2,1)}分</td><td data-label="早期供給優先時の時間">${n(b.f2,1)}分</td><td data-label="総配送量">${a.total}箱</td>`;table.append(tr);
 });
 table.querySelectorAll('[data-scenario]').forEach(b=>b.addEventListener('click',()=>{const num=Number(b.dataset.scenario),s=caseList().find(s=>scenarioNo(s)===num);if(!s)return;Object.assign(state,{gamma:s.gamma,delta:s.delta,manual:null,round:1});render();root.scrollIntoView({behavior:'smooth',block:'start'})}));
}
function drawDetail(c,p){
 const cfg=c.config,result=c.result;
 $('r32-audit').innerHTML=[['連続配分評価 F1*',n(result.p1.f1,6)],['制約下の最良評価 F1',n(result.p0.f1,6)],['許容幅 Δ',n(cfg.delta,2)],['固定立ち寄り作業時間 σₛ',`${cfg.sigmaStop}分`],['総訪問回数',`${p.stopCount}回`],['最終不足量の評価 U',n(p.terminalShortfall,4)],['総移動時間',`${n(p.drive,1)}分`],['不足の時間積分',n(p.timeDeficit,2)]].map(([title,v])=>`<div><small>${title}</small><strong>${v}</strong></div>`).join('');
 $('r32-round-details').innerHTML=[1,2,3].map(r=>{const routes=p.routes.filter(t=>t.round===r);return `<tr><th>第${r}回</th><td>${n(p.roundTimes[r-1],1)}分</td><td>${routes.reduce((a,t)=>a+t.total,0)}箱</td><td>${routes.length}台</td></tr>`}).join('');
 $('r32-route-details').innerHTML=p.routes.map(x=>`<div class="r32-route-text"><b>第${x.round}回・車両${x.truck}</b>　${x.minutes}分　拠点 → ${x.stops.map(s=>`避難所${s.id}（${s.qty}箱）`).join(' → ')} → 拠点</div>`).join('');
}
function render(){
 const c=by(state);if(!c){return;}
 const f=c.result.front,rec=chosenPlan(c),p=f.find(q=>q.id===state.manual)||rec;
 if(!f.some(q=>q.id===state.manual))state.manual=null;
 switchOn('r32-gamma',state.gamma);switchOn('r32-delta',state.delta);switchOn('r32-priority',state.priority);
 const gamma=c.config.gamma;
 $('r32-gamma-values').innerHTML=gamma.map((g,i)=>`<div role="listitem"><small>避難所${i+1}</small><strong>${n(g,1)}</strong></div>`).join('');
 drawScenarioCards();
 $('r32-count').textContent=f.length+'計画';$('r32-fastest').textContent=n(Math.min(...f.map(q=>q.f2)),1)+'分';$('r32-lowest').textContent=n(Math.min(...f.map(q=>q.f3)),3);
 drawChart(c,p,rec);
 drawCandidateTable(c,p,rec);
 $('r32-picked-name').textContent=`計画${p.id}`;$('r32-f2').textContent=n(p.f2,1)+'分';$('r32-f3').textContent=n(p.f3,3);
 const fastest=Math.min(...f.map(q=>q.f2));
 $('r32-reason').textContent=(p.id!==rec.id?'選択中の計画（手動）':'推奨：')+(p.id!==rec.id?'':state.priority==='time'?'最短時間の計画':state.priority==='urgency'?'途中不足度が最小':`最短＋15分以内で途中不足度が最小`);
 drawMap(p);drawBarChart(p);drawSummary(c,p);drawOperatorSummary(c,p);drawScenarioTable();drawDetail(c,p);
}
for(const [id,callback] of [['r32-gamma',v=>state.gamma=v],['r32-delta',v=>state.delta=Number(v)],['r32-priority',v=>state.priority=v]]){
 $(id).addEventListener('click',e=>{const btn=e.target.closest('button[data-value]');if(!btn)return;callback(btn.dataset.value);state.manual=null;state.round=1;render()});
}
root.addEventListener('click',e=>{
 const btn=e.target.closest('[data-round]');
 if(!btn||!btn.closest('.r32-roundtabs'))return;
 const round=Number(btn.dataset.round);
 if(round<1||round>3||round===state.round)return;
 state.round=round;
 const c=by(state),p=c.result.front.find(x=>x.id===state.manual)||chosenPlan(c);
 drawMap(p);drawBarChart(p);drawOperatorSummary(c,p);
});
// A mouse hover or keyboard focus shows each short tooltip without adding page height.
// Tap/click also supports touch devices; clicking outside closes the bubble.
function positionR32Help(button){
 const bubble=button.parentElement?.querySelector('.r32-help-text');if(!bubble)return;
 const r=button.getBoundingClientRect();
 // The full sentence remains one line. On a narrow screen, the bubble scrolls internally.
 const width=Math.min(bubble.scrollWidth,window.innerWidth-24);
 const x=Math.max(12,Math.min(r.left,window.innerWidth-width-12));
 const height=bubble.offsetHeight || 34;
 const y=r.bottom+9+height<window.innerHeight-12 ? r.bottom+9 : Math.max(12,r.top-height-9);
 bubble.style.left=`${Math.round(x)}px`;
 bubble.style.top=`${Math.round(y)}px`;
}
root.querySelectorAll('.r32-help-button').forEach(button=>{
 ['mouseenter','focus','click'].forEach(eventName=>button.addEventListener(eventName,()=>positionR32Help(button)));
 button.addEventListener('click',e=>{
  e.stopPropagation();
  const opening=button.getAttribute('aria-expanded')!=='true';
  root.querySelectorAll('.r32-help-button').forEach(other=>other.setAttribute('aria-expanded','false'));
  button.setAttribute('aria-expanded',String(opening));
 });
 button.addEventListener('mouseleave',()=>button.setAttribute('aria-expanded','false'));
 button.addEventListener('blur',()=>button.setAttribute('aria-expanded','false'));
});
root.addEventListener('click',e=>{if(!e.target.closest('.r32-help-button'))root.querySelectorAll('.r32-help-button').forEach(b=>b.setAttribute('aria-expanded','false'));});
render();
let chartWidth=0;
if(typeof ResizeObserver!=='undefined'){
 const observer=new ResizeObserver(entries=>{
  const w=Math.round(entries[0].contentRect.width);
  if(w===chartWidth)return;
  chartWidth=w;
  const c=by(state);if(!c)return;
  const p=c.result.front.find(q=>q.id===state.manual)||chosenPlan(c);
  drawChart(c,p,chosenPlan(c));
 });
 observer.observe($('r32-plot').parentElement);
}
})();
