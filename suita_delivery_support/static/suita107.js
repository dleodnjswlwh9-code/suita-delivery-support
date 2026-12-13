(() => {
'use strict';
const root=document.getElementById('s107-root'); if(!root)return;
const stage=root.dataset.stage;
const $=id=>document.getElementById(id);
const fmt=(v,d=0)=>Number(v||0).toLocaleString('ja-JP',{minimumFractionDigits:0,maximumFractionDigits:d});
const text=(s)=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const saved=(()=>{try{return JSON.parse(sessionStorage.getItem('s107-prefs')||'{}')}catch{return {}}})();
const state={condition:['A','B','C'].includes(saved.condition)?saved.condition:'A',
 policy:['balanced','early','time'].includes(saved.policy)?saved.policy:'balanced',
 round:1,filter:'',pointId:null, routeId:null,replanned:null,source:null,plan:null};
const HUB={D1:'北部拠点',D2:'南部拠点'};
const name=stageName=>({'data':'データ','allocation':'配分計画','p0':'配送・積込条件','plan':'配送計画','routes':'物資輸送経路','replenishment':'追加補給・再配分','results':'輸送結果'}[stageName]||'');
const priority=p=>({'balanced':'公平性と緊急度','early':'緊急度優先','time':'配送順序優先'}[p]||p);
const metric=values=>`<div class="s107-metrics">${values.map(([label,value])=>`<div><span>${text(label)}</span><strong>${text(value)}</strong></div>`).join('')}</div>`;
const section=(title,inner)=>`<section class="s107-section"><h2>${text(title)}</h2>${inner}</section>`;
const th=(labels)=>`<thead><tr>${labels.map(t=>`<th>${text(t)}</th>`).join('')}</tr></thead>`;
const table=(labels,body,clazz='')=>`<div class="s107-table-wrap"><table class="s107-table ${clazz}">${th(labels)}<tbody>${body}</tbody></table></div>`;
const bar=(label,percent,tail)=>`<div class="s107-barrow"><span>${text(label)}</span><div class="s107-bar"><span style="width:${Math.min(100,Math.max(0,percent))}%"></span></div><span class="s107-bar-label">${text(tail)}</span></div>`;
const searchbar=(label='代表点検索')=>`<div class="s107-filterbar"><label>${label}<input type="search" id="s107-filter" value="${text(state.filter)}" placeholder="代表点名・ID・元避難所ID"></label><span class="s107-count" id="s107-filter-count"></span></div>`;
const pointsMatch=(p)=>!state.filter || [p.id,p.name,p.school,p.depot,p.members.join(' ')].join(' ').toLowerCase().includes(state.filter.toLowerCase());
const setStatus=(msg,isError=false)=>{$('s107-status').className=isError?'s107-loading s107-error':'s107-loading';$('s107-status').textContent=msg;};
function scrollTableOnSearch(callback){
 const input=$('s107-filter');if(!input)return;
 input.addEventListener('input',()=>{state.filter=input.value;callback();});
}
function rowsForPoints(data,mode){
 return data.filter(pointsMatch).map(p=>{
   const row=(mode==='allocation')?`<td class="s107-num">${fmt(p.demand_boxes)}箱</td><td class="s107-num">${fmt(p.assigned_boxes)}箱</td><td class="s107-num">${fmt(p.fulfilment_pct,1)}%</td><td class="s107-num">${fmt(p.gamma,1)}</td>`:
     `<td class="s107-num">${p.depot}</td><td class="s107-num">${fmt(p.demand_boxes)}箱</td><td>${text(p.members.join(' / '))}</td><td class="s107-num">${fmt(p.gamma,1)}</td>`;
   return `<tr><td class="s107-num">${p.id}</td><td class="s107-main-name">${text(p.name)}</td>${row}</tr>`;
 }).join('');
}
function bindFilters(draw){scrollTableOnSearch(draw);}
function renderData(){
 const s=state.source;
 const html=section('配送代表点データ',metric([
   ['元避難所',`${s.summary.raw_shelters}か所`],['配送代表点',`${s.summary.delivery_points}点`],
   ['統合されたグループ',`${s.summary.merged_groups}組`],['必要物資',`${fmt(s.summary.demand_boxes)}箱`]
 ])+`<div class="s107-downloads"><a href="/static/suita107_original.zip" download>元データ一式 ZIP</a><a href="/api/suita107/file/points.csv">代表点一覧 CSV</a><a href="/api/suita107/file/suita107_data.mat">MATLAB データ</a><a href="/api/suita107/file/params.csv">計算条件 CSV</a><a href="/api/suita107/file/time_osm_min.csv">道路時間 CSV</a></div>`);
 const tableBlock=section('代表点の一覧',searchbar()+`<div id="s107-point-list"></div>`);
 $('s107-content').innerHTML=html+tableBlock+`<p class="s107-footer-note">配送代表点は添付データの member_ids に基づきます。150m以内の直線距離による自動統合は行いません</p>`;
 function refresh(){const data=s.points.filter(pointsMatch);$('s107-point-list').innerHTML=table(['ID','配送代表点','拠点','必要箱数','元避難所ID','緊急度'],rowsForPoints(s.points,'data'));$('s107-filter-count').textContent=`${data.length} / ${s.points.length}点`;}refresh();bindFilters(refresh);
}
function renderAllocation(){
 const p=state.plan;
 const rows=rowsForPoints(p.points,'allocation');
 const top=section('配分結果',metric([
   ['必要量',`${fmt(p.total_demand_boxes)}箱`],['使用可能在庫',`${fmt(p.scenario.stock.D1+p.scenario.stock.D2)}箱`],
   ['予定配分量',`${fmt(p.total_boxes)}箱`],['残存物資',`${fmt(p.undispatched)}箱`]
 ])+`<p class="s107-infoline">目標配分率：${fmt(p.scenario.target_rate*100,0)}% / 残存需要：${fmt(p.total_demand_boxes-p.total_boxes)}箱</p>`);
 const hubs=['D1','D2'].map(h=>{
  const demand=state.source.depots.find(d=>d.id===h).demand_boxes;
  const q=p.points.filter(x=>x.depot===h).reduce((n,x)=>n+x.assigned_boxes,0);
  return bar(HUB[h],100*q/demand,`${fmt(q)} / ${fmt(demand)}箱`);
 }).join('');
 const graph=section('拠点別の配分状況',`<div class="s107-barchart">${hubs}</div><p class="s107-infoline">添付データの拠点区分を保持した整数箱数配分です</p>`);
 const listing=section('代表点別の配分量',searchbar()+`<div id="s107-point-list"></div>`);
 $('s107-content').innerHTML=top+graph+listing;
 function refresh(){const data=p.points.filter(pointsMatch);$('s107-point-list').innerHTML=table(['ID','配送代表点','必要量','予定配分量','充足率','緊急度'],rowsForPoints(p.points,'allocation'));$('s107-filter-count').textContent=`${data.length} / 107点`;}refresh();bindFilters(refresh);
}
function renderP0(){
 const s=state.source;const p=state.plan;
 const hubbox=(hub)=>{
  const cfg=p.scenario;
  const d=s.depots.find(x=>x.id===hub);
  return `<div><h3>${HUB[hub]}</h3><dl><dt>担当代表点</dt><dd>${d.n_points}点</dd><dt>必要物資</dt><dd>${fmt(d.demand_boxes)}箱</dd><dt>配備車両</dt><dd>${cfg.vehicles[hub]}台</dd><dt>拠点在庫</dt><dd>${fmt(cfg.stock[hub])}箱</dd></dl></div>`;
 };
 $('s107-content').innerHTML=section('拠点別の配送条件',`<div class="s107-hub">${hubbox('D1')}${hubbox('D2')}</div>`)+
 section('配送・積込条件',`<div class="s107-infoline">目標配分率：${fmt(p.scenario.target_rate*100)}%　（供給条件 ${p.condition}）</div><div class="s107-parameter-grid"><div><span>車両積載量</span><b>100箱 / 台・回</b></div><div><span>配送回数上限</span><b>3回</b></div><div><span>荷下ろし</span><b>0.5分 / 箱</b></div><div><span>立ち寄り作業</span><b>5分 / か所</b></div></div><p class="s107-infoline">積込は1回5分 / 走行は添付OSM移動時間行列を使用</p>`);
}
function plotCoords(){
 const pts=state.source.points,deps=state.source.depots;
 const coords=pts.map(p=>({lon:p.lon,lat:p.lat})).concat(deps.map(d=>({lon:d.lon,lat:d.lat})));
 const lo=Math.min(...coords.map(p=>p.lon)),hi=Math.max(...coords.map(p=>p.lon));
 const l1=Math.min(...coords.map(p=>p.lat)),l2=Math.max(...coords.map(p=>p.lat));
 const toXY=p=>[52+((p.lon-lo)/(hi-lo||1))*826,40+(1-(p.lat-l1)/(l2-l1||1))*435];
 return toXY;
}
function mapMarkup(routes=null){
 const s=state.source,xy=plotCoords(),W=930,H=520;
 let paths='';
 if(Array.isArray(routes) && routes.length){
  for(const route of routes){
   const d=s.depots.find(x=>x.id===route.depot);
   const items=[d,...route.stops.map(stop=>s.points.find(p=>p.id===stop.id)),d];
   const points=items.map(x=>xy(x).join(',')).join(' ');
   paths+=`<polyline points="${points}" fill="none" stroke="${route.depot==='D1'?'#bc3f39':'#217a9d'}" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round" opacity=".8"/>`;
  }
 }
 const dots=s.points.map(p=>{
   const [x,y]=xy(p);const selected=state.pointId===p.id;
   return `<circle data-point-id="${p.id}" class="s107-map-dot" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${selected?7:4.6}" fill="${selected?'#b33d3c':p.depot==='D1'?'#2c7294':'#61a287'}" stroke="white" stroke-width="1.7"><title>${text(p.name)} / ${p.demand_boxes}箱 / ${text(p.members.join(', '))}</title></circle>`;
 }).join('');
 const hubs=s.depots.map(d=>{const[x,y]=xy(d);return `<g><rect x="${x-9}" y="${y-9}" width="18" height="18" fill="#bd513b" stroke="white" stroke-width="2" transform="rotate(45 ${x} ${y})"/><text x="${x+14}" y="${y+6}" font-size="18" fill="#111">${d.id}</text></g>`}).join('');
 return `<svg class="s107-svg" id="s107-map" viewBox="0 0 ${W} ${H}" role="img" aria-label="107配送代表点の位置">`+
 `<rect width="${W}" height="${H}" fill="#f2f6f8"/>`+
 `<g stroke="#dfe8ed" stroke-width="1">`+Array.from({length:5},(_,i)=>`<line x1="${80+i*195}" y1="22" x2="${80+i*195}" y2="498"/>`).join('')+Array.from({length:4},(_,i)=>`<line x1="22" y1="${80+i*120}" x2="908" y2="${80+i*120}"/>`).join('')+`</g>`+
 paths+dots+hubs+`</svg>`;
}
function bindMapClicks(){const svg=$('s107-map');if(!svg)return;svg.querySelectorAll('[data-point-id]').forEach(dot=>dot.addEventListener('click',()=>{
  state.pointId=Number(dot.dataset.pointId);render();
 }));}
function selectedPointNote(){
 const p=state.source.points.find(x=>x.id===state.pointId) || state.source.points[0];
 return `<div class="s107-selected-note"><b>${text(p.name)}</b>　代表点ID ${p.id} / ${HUB[p.depot]}<br>元避難所ID：${text(p.members.join(' / '))}　必要量：${fmt(p.demand_boxes)}箱　緊急度：${fmt(p.gamma,1)}<br>座標：${p.lat.toFixed(6)}, ${p.lon.toFixed(6)}</div>`;
}
function renderPlan(){
 const s=state.source;
 const merged=s.points.filter(p=>p.members.length>1);
 const intro=section('107配送代表点',metric([
  ['元避難所',`${s.summary.raw_shelters}か所`],['配送代表点',`${s.summary.delivery_points}点`],['複数避難所の統合',`${merged.length}組`],['拠点',`${s.summary.depot_count}か所`]
 ]));
 const map=section('代表点の位置と元避難所',`<div class="s107-2col"><div class="s107-map-column"><div class="s107-map-action"><h3>配送代表点の位置（座標図）</h3><span class="s107-map-hint">●代表点　◆輸送拠点</span></div>${mapMarkup()}${selectedPointNote()}</div><div class="s107-subpanel">${searchbar('代表点・避難所IDを探す')}<div class="s107-searchrows" id="s107-point-list"></div></div></div>`);
 $('s107-content').innerHTML=intro+map;
 function refresh(){
  const data=s.points.filter(pointsMatch);
  $('s107-point-list').innerHTML=table(['代表点','元避難所ID','箱数'],data.map(p=>`<tr data-show-id="${p.id}" class="${p.id===state.pointId?'s107-point-selected':''}"><td class="s107-main-name">${text(p.name)}</td><td>${text(p.members.join(' / '))}</td><td class="s107-num">${fmt(p.demand_boxes)}</td></tr>`).join(''));
  $('s107-filter-count').textContent=`${data.length}点`;
  $('s107-point-list').querySelectorAll('[data-show-id]').forEach(row=>row.addEventListener('click',()=>{state.pointId=Number(row.dataset.showId);render()}));
 }refresh();bindFilters(refresh);bindMapClicks();
}
function effectivePlan(){
 const base=state.plan,rep=state.replanned;
 if(!rep)return base;
 const byId=new Map(rep.point_allocations.map(x=>[x.id,x]));
 return {...base,routes:rep.routes,rounds:rep.rounds,total_boxes:rep.total_boxes,
   completion_min:rep.completion_min,undispatched:rep.remaining_stock,
   points:base.points.map(x=>{
     const count=byId.get(x.id)?.total_boxes??0;
     return {...x,assigned_boxes:count,fulfilment_pct:Math.round(count/Math.max(1,x.demand_boxes)*1000)/10};
   })};
}
function renderRoutes(){
 const p=effectivePlan();
 const active=state.round;
 const routes=p.routes.filter(r=>r.round===active);
 const summary=p.rounds.find(r=>r.round===active)||{round:active,boxes:0,duration_min:0,vehicles:0,destinations:0};
 const tabs=`<div class="s107-round-tabs">${p.rounds.map(x=>x.round).map(r=>`<button type="button" data-round="${r}" class="${r===active?'active':''}">第${r}回</button>`).join('')}</div>`;
 const intro=section('全配送回の計画',metric([
  ['配送量合計',`${fmt(p.total_boxes)}箱`],['配送回数',`${p.rounds.length}回`],['予定完了時間',`${fmt(p.completion_min,1)}分`],['使用可能車両',`${p.scenario.vehicles.D1+p.scenario.vehicles.D2}台`]
 ])+(state.replanned?'<p class="s107-infoline">追加補給・再配分案を表示中　元の配送計画に戻すには供給条件を変更してください</p>':''));
 const lines=routes.map(r=>`<div class="s107-route-item"><div class="s107-route-item-head"><span>${HUB[r.depot]} 車両${r.vehicle}</span><span>${fmt(r.boxes)}箱 / ${fmt(r.minutes,1)}分</span></div><p>${HUB[r.depot]} → ${r.stops.map(s=>`${text(s.name)} ${s.boxes}箱`).join(' → ')} → ${HUB[r.depot]}</p></div>`).join('');
 const body=section('配送回別の輸送経路',tabs+metric([
  [`第${active}回の配送量`,`${fmt(summary.boxes)}箱`],['使用車両',`${summary.vehicles}台`],['所要時間',`${fmt(summary.duration_min,1)}分`],['配送した代表点',`${summary.destinations}点`]
 ])+`<div class="s107-2col" style="margin-top:18px"><div>${mapMarkup(routes)}<p class="s107-infoline">経路線は代表点を結ぶ概略図であり道路形状を示すものではありません</p></div><div class="s107-subpanel"><h3>車両別の経路</h3><div class="s107-route-list">${lines||'配送なし'}</div></div></div>`);
 $('s107-content').innerHTML=intro+body;
 root.querySelectorAll('[data-round]').forEach(btn=>btn.addEventListener('click',()=>{state.round=Number(btn.dataset.round);render()}));
 bindMapClicks();
}
function renderResults(){
 const p=effectivePlan();
 const intro=section('配送結果',metric([
 ['総配送量',`${fmt(p.total_boxes)}箱`],['元の拠点在庫',`${fmt(p.scenario.stock.D1+p.scenario.stock.D2)}箱`],
 ['在庫未配分',`${fmt(p.undispatched)}箱`],['予定完了時間',`${fmt(p.completion_min,1)}分`]
 ]));
 const round=section('配送回別の集計',table(['配送回','配送箱数','車両数','所要時間','配送代表点'],p.rounds.map(r=>`<tr><td>第${r.round}回</td><td class="s107-num">${fmt(r.boxes)}箱</td><td class="s107-num">${r.vehicles}台</td><td class="s107-num">${fmt(r.duration_min,1)}分</td><td class="s107-num">${r.destinations}点</td></tr>`).join('')));
 const perPoint=section('代表点ごとの配送量',searchbar()+`<div id="s107-point-list"></div>`);
 $('s107-content').innerHTML=intro+round+perPoint;
 function refresh(){const data=p.points.filter(pointsMatch);$('s107-point-list').innerHTML=table(['ID','配送代表点','必要量','配送箱数','充足率','緊急度'],rowsForPoints(p.points,'allocation'));$('s107-filter-count').textContent=`${data.length} / 107点`;}refresh();bindFilters(refresh);
}
function resultAfterReplan(result){
 if(!result)return '';
 const r=result;
 return `<div class="s107-result-box" id="s107-result-box"><h3>再配分の結果</h3>`+metric([
  ['追加補給を含む総配送量',`${fmt(r.total_boxes)}箱`],['再配分前の配送量',`${fmt(r.delivered_before)}箱`],
  ['未配分の在庫',`${fmt(r.remaining_stock)}箱`],['合計所要時間',`${fmt(r.completion_min,1)}分`]
 ])+`<div class="s107-infoline">第${r.after_round}回終了後に追加補給　北部${fmt(r.additional.D1)}箱 / 南部${fmt(r.additional.D2)}箱</div>`+
 table(['配送回','配送箱数','車両数','所要時間','配送代表点'],r.rounds.map(x=>`<tr><td>第${x.round}回</td><td class="s107-num">${fmt(x.boxes)}箱</td><td class="s107-num">${x.vehicles}台</td><td class="s107-num">${fmt(x.duration_min,1)}分</td><td class="s107-num">${x.destinations}点</td></tr>`).join(''))+`</div>`;
}
function renderReplenishment(){
 const p=state.plan;const current=state.replanned;
 const html=section('再配分を行う時点',metric([
  ['初期配送計画',`${fmt(p.total_boxes)}箱`],['基本在庫',`${fmt(p.scenario.stock.D1+p.scenario.stock.D2)}箱`],
  ['配送回数','3回'],['既定の追加補給',`第1回終了後`]
 ])+`<div class="s107-infoline">配送実績ではなく、選択した計画の各回完了を反映した試算です</div>`);
 const inputs=section('追加補給・再配分',`<div class="s107-form">
 <label>再配分の時点<select id="s107-after"><option value="1">第1回終了後</option><option value="2">第2回終了後</option><option value="3">第3回終了後</option></select></label>
 <label>北部追加補給（箱）<input id="s107-add-north" type="number" min="0" max="20000" step="1" value="381"></label>
 <label>南部追加補給（箱）<input id="s107-add-south" type="number" min="0" max="20000" step="1" value="387"></label>
 <label>優先基準<select id="s107-next-policy"><option value="balanced">公平性と緊急度</option><option value="early">緊急度優先</option><option value="time">配送順序優先</option></select></label></div>
 <div style="margin-top:15px;display:flex;justify-content:flex-end;align-items:center;gap:14px;flex-wrap:wrap"><span id="s107-replan-status" role="status"></span><button type="button" id="s107-do-replan" class="s107-action">再配分を実施</button></div>
 <div id="s107-result-under-button">${resultAfterReplan(current)}</div>`);
 $('s107-content').innerHTML=html+inputs;
 if(current){
  $('s107-after').value=String(current.after_round);
  $('s107-add-north').value=String(current.additional.D1);
  $('s107-add-south').value=String(current.additional.D2);
  $('s107-next-policy').value=current.next_priority;
 }
 const btn=$('s107-do-replan');btn.addEventListener('click',async()=>{
  const addD1=Number($('s107-add-north').value),addD2=Number($('s107-add-south').value);
  if(![addD1,addD2].every(v=>Number.isInteger(v)&&v>=0&&v<=20000)){
   $('s107-replan-status').textContent='追加補給量は0〜20000箱の整数で入力してください';return;
  }
  btn.disabled=true;$('s107-replan-status').textContent='再配分を計算中';
  try{
   const response=await fetch('/api/suita107/replan',{method:'POST',headers:{'Content-Type':'application/json'},
    body:JSON.stringify({condition:state.condition,policy:state.policy,after_round:Number($('s107-after').value),
      additional:{D1:addD1,D2:addD2},next_priority:$('s107-next-policy').value})});
   const res=await response.json();if(!response.ok)throw Error(res.error||'計算できませんでした');
   state.replanned=res;sessionStorage.setItem('s107-replanned',JSON.stringify(res));
   $('s107-result-under-button').innerHTML=resultAfterReplan(res);
   $('s107-replan-status').textContent='再配分の結果を表示しました';
   $('s107-result-box')?.scrollIntoView({behavior:'smooth',block:'nearest'});
  }catch(err){$('s107-replan-status').textContent=err.message;}
  finally{btn.disabled=false;}
 });
}
function render(){
 if(!state.source||!state.plan)return;
 $('s107-condition').value=state.condition;$('s107-policy').value=state.policy;
 switch(stage){
 case 'data':renderData();break;
 case 'allocation':renderAllocation();break;
 case 'p0':renderP0();break;
 case 'plan':renderPlan();break;
 case 'routes':renderRoutes();break;
 case 'replenishment':renderReplenishment();break;
 case 'results':renderResults();break;
 }
}
async function load(){
 try{
  setStatus('代表点と配送データを読み込んでいます');
  if(!state.source){const r=await fetch('/api/suita107/source');if(!r.ok)throw Error('代表点データを取得できません');state.source=await r.json();}
  const r=await fetch(`/api/suita107/plan?condition=${state.condition}&policy=${state.policy}`);
  if(!r.ok)throw Error('配送計画を取得できません');state.plan=await r.json();
  let savedReplan=null;
  try{savedReplan=JSON.parse(sessionStorage.getItem('s107-replanned')||'null')}catch{}
  state.replanned=savedReplan?.condition===state.condition&&savedReplan?.origin_policy===state.policy?savedReplan:null;
  setStatus('');render();
 }catch(err){setStatus(err.message,true);}
}
$('s107-condition').addEventListener('change',()=>{state.condition=$('s107-condition').value;sessionStorage.removeItem('s107-replanned');sessionStorage.setItem('s107-prefs',JSON.stringify({condition:state.condition,policy:state.policy}));load();});
$('s107-policy').addEventListener('change',()=>{state.policy=$('s107-policy').value;sessionStorage.removeItem('s107-replanned');sessionStorage.setItem('s107-prefs',JSON.stringify({condition:state.condition,policy:state.policy}));load();});
load();
})();
