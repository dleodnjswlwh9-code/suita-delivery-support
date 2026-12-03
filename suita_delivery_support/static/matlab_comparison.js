(()=>{
'use strict';
const root=document.getElementById('matlab-comparison');if(!root)return;
const cases=JSON.parse(document.getElementById('mc-data').textContent);
const $=id=>document.getElementById(id);
const digits=(n,m=2)=>Number(n).toLocaleString('ja-JP',{maximumFractionDigits:m});
const state={target:.5,gamma:'vary',delta:.02,keep:true,priority:'time',manual:null,diff:'urgency'};
const gammaType=c=>c.gamma.every(x=>x===1)?'uniform':'vary';
const validCases=cases.filter(c=>c.config.round===1&&c.config.stock===40&&c.config.demand?.length===6);
const equals=(x,y)=>Math.abs(Number(x)-Number(y))<1e-7;
const find=(s)=>validCases.find(c=>equals(c.config.target,s.target)&&equals(c.config.delta,s.delta)&&c.config.keep===s.keep&&gammaType(c.config)===s.gamma&&c.config.gamma[1]!==(s.gamma==='vary'?2:1));
function getCase(s){return validCases.find(c=>equals(c.config.target,s.target)&&equals(c.config.delta,s.delta)&&c.config.keep===s.keep&&gammaType(c.config)===s.gamma&& (s.gamma!=='vary'||equals(c.config.gamma[1],1.7)));}
function selectPlan(c,priority=state.priority){
 const front=c?.result?.front||[];if(!front.length)return null;
 const fast=Math.min(...front.map(p=>p.f2));
 if(priority==='time')return [...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0];
 if(priority==='urgency')return [...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
 return [...front].filter(p=>p.f2<=fast+15+1e-7).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
}
const buttonActive=(id,value)=>$(id).querySelectorAll('button[data-value]').forEach(btn=>{
 const same=btn.dataset.value===String(value);btn.classList.toggle('on',same);btn.setAttribute('aria-pressed',String(same));
});
function firstRoundShelter(plan,id){return plan.routes.filter(r=>r.round===1).flatMap(r=>r.stops).filter(s=>s.id===id).reduce((v,s)=>v+s.qty,0);}
function paintChart(c,selected,recommended){
 const front=c.result.front;const f2s=front.map(p=>p.f2),f3s=front.map(p=>p.f3),loX=Math.min(...f2s)-4,hiX=Math.max(...f2s)+5,loY=Math.min(...f3s)-.12,hiY=Math.max(...f3s)+.12;
 const x=n=>55+(n-loX)/(hiX-loX)*438,y=n=>363-(n-loY)/(hiY-loY)*305;
 let s='<path d="M55 43V363H494" stroke="#587389" stroke-width="1.5" fill="none"/><text x="277" y="424" text-anchor="middle" font-size="15" fill="#284962" font-weight="700">配送時間 F2（分）</text><text x="12" y="18" font-size="13" fill="#284962">途中不足度 F3</text>';
 for(let k=0;k<5;k++){const vx=loX+(hiX-loX)*k/4,vy=loY+(hiY-loY)*k/4;s+=`<line x1="55" x2="494" y1="${y(vy)}" y2="${y(vy)}" stroke="#d6e1e9"/><text x="45" y="${y(vy)+5}" font-size="11" text-anchor="end" fill="#47657e">${digits(vy,2)}</text><text x="${x(vx)}" y="393" font-size="11" text-anchor="middle" fill="#47657e">${digits(vx,0)}</text>`;}
 for(const p of front){const is=selected.id===p.id,rec=recommended.id===p.id;
 s+=`<g data-plan="${p.id}" role="button" tabindex="0" aria-label="計画${p.id}・配送時間${p.f2}分"><circle cx="${x(p.f2)}" cy="${y(p.f3)}" r="${is?9:7}" fill="${is?'#b52f36':'#236da5'}" stroke="${rec?'#b52f36':'#ffffff'}" stroke-width="${rec?4:2}"/><text x="${x(p.f2)}" y="${y(p.f3)-14}" font-size="14" font-weight="700" text-anchor="middle" fill="#173b59">案${p.id}</text></g>`;}
 $('mc-chart').innerHTML=s;root.querySelectorAll('#mc-chart [data-plan]').forEach(el=>{const run=()=>{state.manual=Number(el.dataset.plan);render()};el.addEventListener('click',run);el.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();run()}});});
}
function paintRuleOutcomes(c){
 const front=c?.result?.front||[];const container=$('mc-priority-results');container.textContent='';
 if(!front.length){$('mc-priority-guidance').textContent='配送候補がありません。';return;}
 const names={time:'① 配送時間優先',urgency:'② 早期供給優先',balance:'③ 時間・早期供給の両立'};
 for(const rule of ['time','urgency','balance']){
   const p=selectPlan(c,rule);if(!p)continue;
   const card=document.createElement('div');card.className='mc-priority-item';
   if(rule===state.priority)card.classList.add('is-active');
   const label=document.createElement('span');label.textContent=names[rule];
   const id=document.createElement('strong');id.textContent=`案${p.id}`;
   const metrics=document.createElement('small');metrics.textContent=`${digits(p.f2,1)}分 · 不足度 ${digits(p.f3,3)} · ${digits(p.total,0)}箱`;
   card.append(label,id,metrics);container.append(card);
 }
 const ids=new Set(['time','urgency','balance'].map(rule=>selectPlan(c,rule)?.id));
 $('mc-priority-guidance').textContent=front.length===1
 ?'比較可能な計画は1案のみです。優先基準を変えても配送時間・配送量・経路は同じです。'
 :ids.size===1
 ?'現在の候補では、3つの優先基準が同じ案を選びます。'
 :state.manual?'現在は手動選択中です。'
 :'';
}
function paintSelectedRoutes(p){
 const node=$('mc-selected-routes');node.textContent='';
 for(const r of p?.routes||[]){
   const row=document.createElement('div');row.className='mc-selected-route';
   const label=document.createElement('b');label.textContent=`第${r.round}回・車両${r.truck}　${digits(r.total,0)}箱（${digits(r.minutes,1)}分）`;
   const path=document.createElement('span');path.textContent='拠点 → '+(r.stops||[]).map(x=>`避難所${x.id}（${digits(x.qty,0)}箱）`).join(' → ')+' → 拠点';
   row.append(label,path);node.append(row);
 }
 if(!node.childElementCount)node.textContent='配送経路の記録がありません。';
}
function paintAllocation(c,selected){const demands=c.config.demand;const max=Math.max(...demands);$('mc-alloc').innerHTML=selected.finalAllocation.map((q,i)=>{
 const v=Math.max(0,Math.min(100,q/demands[i]*100));return `<div class="mc-alloc-row"><span>避難所${i+1}</span><div class="mc-bar"><i style="width:${v}%"></i></div><b>${digits(q,0)} / ${digits(demands[i],0)}箱</b></div>`;
}).join('');}
function paintDifference(c){
 const type=state.diff;let other={...state},heading='',main='';
 if(type==='urgency'){other.gamma=state.gamma==='vary'?'uniform':'vary';heading='緊急度（一律 ↔ 避難所別）';}
 if(type==='delta'){other.delta=state.delta===0?.02:0;heading='許容幅 Δ（0 ↔ 0.02）';}
 if(type==='target'){other.target=state.target===.5?.6:.5;heading='目標配分率（50% ↔ 60%）';}
 if(type==='keep'){other.keep=!state.keep;heading='総量下限（あり ↔ なし）';}
 let b=getCase(other);if(!b){$('mc-diff').innerHTML=`<div class="mc-unavailable">${heading}：比較先の組合せは保存済みMATLAB結果にありません。ほかの設定に切り替えてください。</div>`;return;}
 const early=x=>[...x.result.front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0];
 const a=type==='urgency'?early(c):selectPlan(c),bp=type==='urgency'?early(b):selectPlan(b);const aShel=firstRoundShelter(a,2),bShel=firstRoundShelter(bp,2);
 let point=type==='urgency'?`避難所2への第1回配送：${aShel}箱 → ${bShel}箱`:
 type==='delta'?`候補数：${c.result.front.length}案 → ${b.result.front.length}案`:
 type==='target'?`目標量：${digits(c.config.target*90,0)}箱 → ${digits(b.config.target*90,0)}箱`:
 `配送量：${a.total}箱 → ${bp.total}箱`;
 const note=type==='urgency'?'緊急度は配分量そのものを固定せず、早期供給の評価に影響します。':type==='delta'?'配分評価の許容幅が変わると、許容される配送候補が変わります。':type==='target'?'目標が高くなると不足の評価値も変わります。':'総量下限なしでは、物資を残す計画が含まれる場合があります。';
 $('mc-diff').innerHTML=`<div class="mc-diff-cards"><div><small>現在の条件${type==='urgency'?'（早期供給優先）':''}</small><b>案${a.id}・${digits(a.f2,1)}分</b><span>途中不足度 ${digits(a.f3,3)}</span><span>配送 ${a.total}箱</span></div><span class="mc-diff-arrow" aria-hidden="true">→</span><div><small>比較する条件${type==='urgency'?'（早期供給優先）':''}</small><b>案${bp.id}・${digits(bp.f2,1)}分</b><span>途中不足度 ${digits(bp.f3,3)}</span><span>配送 ${bp.total}箱</span></div></div><p class="mc-diff-conclusion">${point}</p>`;
}
function render(){
 let c=getCase(state);const stateNote=$('mc-input-note');
 if(!c){const available=validCases.filter(x=>equals(x.config.target,state.target)&&x.config.keep===state.keep&&gammaType(x.config)===state.gamma&&(state.gamma!=='vary'||equals(x.config.gamma[1],1.7)));if(available.length){state.delta=available[0].config.delta;c=getCase(state);stateNote.textContent=`該当するΔの保存データがないため、Δ=${state.delta}の結果を表示しています。`;}else{stateNote.textContent='この条件のMATLAB保存結果はありません。入力条件を変更してください。';$('mc-chart').innerHTML='';$('mc-plans').innerHTML='';$('mc-diff').textContent='保存結果がありません。';$('mc-priority-results').textContent='';$('mc-priority-guidance').textContent='保存された候補がありません。';$('mc-selected-routes').textContent='';return;}}
 else stateNote.textContent='';
 const need=c.config.demand.reduce((sum,d)=>sum+Number(d),0);
 const goal=need*Number(c.config.target),stock=Number(c.config.stock),lack=Math.max(0,goal-stock);
 $('mc-total-demand').textContent=`${digits(need,0)}箱`;
 $('mc-target-stock').textContent=`${digits(goal,1)}箱`;
 $('mc-stock-summary').textContent=`在庫 ${digits(stock,0)}箱`;
 $('mc-target-shortfall').textContent=lack>0?`目標まで不足 ${digits(lack,1)}箱`:'目標供給量を確保';
 $('mc-supply-fill').style.width=`${Math.min(100,Math.max(0,stock/Math.max(goal,1)*100))}%`;
 $('mc-front-count').textContent=`${c.result.front.length}案`;
 $('mc-front-min-time').textContent=`${digits(Math.min(...c.result.front.map(p=>p.f2)),1)}分`;
 $('mc-front-min-shortfall').textContent=digits(Math.min(...c.result.front.map(p=>p.f3)),3);
 buttonActive('mc-target',state.target);buttonActive('mc-gamma',state.gamma);buttonActive('mc-delta',state.delta);buttonActive('mc-keep',state.keep?'yes':'no');buttonActive('mc-priorities',state.priority);buttonActive('mc-diff-mode',state.diff);
 $('mc-urgency').innerHTML=c.config.gamma.map((v,i)=>`<div><span>${i+1}</span><b>${digits(v,1)}</b></div>`).join('');
 paintRuleOutcomes(c);
 const best=selectPlan(c),selected=c.result.front.find(x=>x.id===state.manual)||best;if(state.manual&&!c.result.front.some(x=>x.id===state.manual))state.manual=null;
 paintChart(c,selected,best);$('mc-plans').innerHTML=c.result.front.map(p=>`<tr class="${p.id===selected.id?'mc-selected':''}"><td>案${p.id}${p.id===best.id?' <em>推奨</em>':''}</td><td>${digits(p.f2,1)}分</td><td>${digits(p.f3,3)}</td><td>${digits(p.total,0)}箱</td><td><button type="button" data-plan="${p.id}" aria-pressed="${p.id===selected.id}">${p.id===selected.id?'表示中':'表示'}</button></td></tr>`).join('');
 root.querySelectorAll('#mc-plans button[data-plan]').forEach(btn=>btn.addEventListener('click',()=>{state.manual=Number(btn.dataset.plan);render()}));
 $('mc-pick-label').textContent=state.manual&&state.manual!==best.id?'表示中の計画（手動選択）':'推奨計画';$('mc-plan-id').textContent=`案${selected.id}`;
 const fastest=Math.min(...c.result.front.map(p=>p.f2));$('mc-reason').textContent=state.manual&&state.manual!==best.id?'候補一覧から手動で選択しました。':state.priority==='time'?'保存済み候補の中で配送時間が最短です。':state.priority==='urgency'?'緊急度を考慮した途中不足度が最小です。':`最短${digits(fastest,1)}分＋15分以内で途中不足度が最小です。`;
 $('mc-f2').textContent=`${digits(selected.f2,1)}分`;$('mc-f3').textContent=digits(selected.f3,3);$('mc-total').textContent=`${selected.total}箱`;
 paintSelectedRoutes(selected);paintAllocation(c,selected);paintDifference(c);
}
for(const [id,key,coerce] of [['mc-target','target',Number],['mc-gamma','gamma',String],['mc-delta','delta',Number],['mc-keep','keep',v=>v==='yes'],['mc-priorities','priority',String],['mc-diff-mode','diff',String]]){
 $(id).addEventListener('click',e=>{const btn=e.target.closest('button[data-value]');if(!btn)return;state[key]=coerce(btn.dataset.value);if(key!=='priority'&&key!=='diff')state.manual=null;if(key==='priority')state.manual=null;render();});
}
render();
})();