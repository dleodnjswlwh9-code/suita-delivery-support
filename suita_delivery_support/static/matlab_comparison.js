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
  s+=`<line x1="${left}" x2="${right}" y1="${y(yy)}" y2="${y(yy)}" stroke="#d5e0e8" stroke-width="1"/><text x="${left-8}" y="${y(yy)+5}" text-anchor="end" font-size="15" fill="#000000">${n(yy,2)}</text>`;
 }
 for(let i=0;i<tickCount;i++){
  const xx=minX+(maxX-minX)*i/(tickCount-1);
  s+=`<text x="${x(xx)}" y="311" text-anchor="middle" font-size="15" fill="#000000">${n(xx,0)}</text>`;
 }
 // Both axes have EXACTLY the same opaque pure-black color and stroke width.
 s+=`<path d="M${left} ${top}V${bottom}H${right}" stroke="#000000" stroke-width="2" fill="none"/>`;
 s+=`<text x="${width/2}" y="336" text-anchor="middle" font-size="17" font-weight="700" fill="#000000">配送時間 F2（分）</text>`;
 s+=`<text x="${left-4}" y="25" font-size="17" font-weight="700" fill="#000000">途中不足度 F3</text>`;
 const points=[...f].sort((a,b)=>a.f2-b.f2||a.f3-b.f3);
 for(const p of points){
  const active=p.id===selected.id,rec=p.id===recommended.id;
  s+=`<g data-plan="${p.id}" role="button" tabindex="0" aria-label="計画${p.id}: ${n(p.f2,1)}分、途中不足度${n(p.f3,3)}"><circle cx="${x(p.f2)}" cy="${y(p.f3)}" r="${active?9:7}" fill="${active?'#dc624d':'#16758d'}" stroke="${rec?'#000000':'#ffffff'}" stroke-width="${rec?2.3:1.5}"/><text x="${x(p.f2)}" y="${y(p.f3)-13}" text-anchor="middle" font-size="${width<390?14:16}" font-weight="750" fill="#24384b">${p.id}</text></g>`;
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
 for(let k=0;k<=7;k++)content+=`<line x1="${X(k)}" y1="25" x2="${X(k)}" y2="265" stroke="#d7dce2"/><line x1="45" y1="${Y(k)}" x2="490" y2="${Y(k)}" stroke="#d7dce2"/>`;
 const routes=p.routes.filter(rt=>rt.round===state.round);
 for(const rt of routes){
 const ids=[0,...rt.stops.map(v=>v.id),0];content+=`<polyline points="${ids.map(i=>coords[i]).map(v=>`${X(v[0])},${Y(v[1])}`).join(' ')}" fill="none" stroke="${rt.truck===1?'#c24132':'#216ba0'}" stroke-width="4.5" stroke-linejoin="round" stroke-linecap="round" opacity=".9"/>`;
 }
 coords.forEach((v,i)=>{content+=`<circle cx="${X(v[0])}" cy="${Y(v[1])}" r="${i===0?17:14}" fill="${i===0?'#162b3c':'white'}" stroke="${i===0?'#162b3c':'#333'}" stroke-width="2.5"/><text x="${X(v[0])}" y="${Y(v[1])+5}" fill="${i===0?'white':'#111'}" font-size="17" font-weight="800" text-anchor="middle">${i===0?'拠':i}</text>`});
 $('r32-map').innerHTML=content;
 const list=$('r32-route-list');list.textContent='';for(const rt of routes){const div=document.createElement('div');div.className='r32-route-item';div.innerHTML=`<span class="r32-vehicle-color ${rt.truck===1?'r32-red':'r32-blue'}"></span><b>車両${rt.truck}</b> <span>${n(rt.minutes,1)}分 / ${n(rt.total,0)}箱</span><small>拠点 → ${rt.stops.map(q=>`避難所${q.id}（${q.qty}箱）`).join(' → ')} → 拠点</small>`;list.append(div)}
 if(!routes.length)list.textContent='この回は配送しません。';
 root.querySelectorAll('#r32-roundtabs button').forEach(btn=>{const current=Number(btn.dataset.round)===state.round;btn.classList.toggle('on',current);btn.setAttribute('aria-pressed',String(current))});
}
function drawSummary(c,p){
 $('r32-allocation').innerHTML='<h3>避難所別の最終配送量</h3>'+p.allocation.map((q,i)=>`<div class="r32-alloc-row"><span>避難所${i+1}</span><div class="r32-progress"><i style="width:${Math.max(0,Math.min(100,q/c.config.demand[i]*100))}%"></i></div><b>${q} / ${c.config.demand[i]}箱</b></div>`).join('');
}
function drawFirstRoundTable(c,selected){
 const table=$('r32-first-quantities');table.textContent='';
 for(const p of c.result.front){
   const quantities=Array(6).fill(0);
   p.routes.filter(rt=>rt.round===1).forEach(rt=>rt.stops.forEach(t=>{quantities[t.id-1]+=t.qty}));
   const tr=document.createElement('tr');if(p.id===selected.id)tr.className='r32-active-row';
   const th=document.createElement('th');th.textContent=`計画${p.id}`;tr.append(th);
   quantities.forEach((qty,i)=>{const td=document.createElement('td');td.textContent=qty>0?`${qty}箱`:'—';if(qty>0)td.className='r32-positive-quantity';td.dataset.label=`避難所${i+1}`;tr.append(td)});
   tr.style.cursor='pointer';tr.addEventListener('click',()=>{state.manual=p.id;state.round=1;render()});table.append(tr);
 }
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
 $('r32-plans').innerHTML=f.map(q=>`<tr class="${q.id===p.id?'r32-active-row':''}"><th>計画${q.id}${q.id===rec.id?'<small class="r32-recommended">推奨</small>':''}</th><td data-label="配送時間">${n(q.f2,1)}分</td><td data-label="途中不足度">${n(q.f3,3)}</td><td data-label="訪問数">${q.stopCount}</td><td data-label="選択"><button data-plan="${q.id}" type="button">${q.id===p.id?'表示中':'表示'}</button></td></tr>`).join('');
 root.querySelectorAll('#r32-plans button').forEach(btn=>btn.addEventListener('click',()=>{state.manual=Number(btn.dataset.plan);state.round=1;render()}));
 $('r32-picked-name').textContent=`計画${p.id}`;$('r32-f2').textContent=n(p.f2,1)+'分';$('r32-f3').textContent=n(p.f3,3);
 const fastest=Math.min(...f.map(q=>q.f2));
 $('r32-reason').textContent=(p.id!==rec.id?'選択中の計画（手動）':'推奨：')+(p.id!==rec.id?'':state.priority==='time'?'最短時間の計画':state.priority==='urgency'?'途中不足度が最小':`最短＋15分以内で途中不足度が最小`);
 drawMap(p);drawSummary(c,p);drawFirstRoundTable(c,p);drawScenarioTable();drawDetail(c,p);
}
for(const [id,callback] of [['r32-gamma',v=>state.gamma=v],['r32-delta',v=>state.delta=Number(v)],['r32-priority',v=>state.priority=v]]){
 $(id).addEventListener('click',e=>{const btn=e.target.closest('button[data-value]');if(!btn)return;callback(btn.dataset.value);state.manual=null;state.round=1;render()});
}
$('r32-roundtabs').addEventListener('click',e=>{const btn=e.target.closest('button[data-round]');if(!btn)return;state.round=Number(btn.dataset.round);const c=by(state),p=c.result.front.find(x=>x.id===state.manual)||chosenPlan(c);drawMap(p)});

// Short, on-demand explanations. These controls do not change calculation parameters.
root.querySelectorAll('.r32-help-button').forEach(button=>{
 button.addEventListener('click',()=>{
  const content=$(button.getAttribute('aria-controls'));
  const opening=content.hidden;
  root.querySelectorAll('.r32-help-button').forEach(other=>{
   other.setAttribute('aria-expanded','false');
   $(other.getAttribute('aria-controls')).hidden=true;
  });
  content.hidden=!opening;
  button.setAttribute('aria-expanded',String(opening));
 });
});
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
