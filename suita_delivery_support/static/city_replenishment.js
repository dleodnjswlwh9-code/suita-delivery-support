(()=>{
  'use strict';
  const $=id=>document.getElementById(id),get=k=>{try{return JSON.parse(sessionStorage.getItem(k)||'null')}catch{return null}};
  const fmt=n=>Number(n).toLocaleString('ja-JP',{maximumFractionDigits:1});
  const escape=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
  const saved=get('p2Result'),allocation=get('allocationPlan'),previous=get('rollingProgress'),flow=get('cityPendingReplan');
  const plan=saved?.result,period=Number(previous?.period||1);
  function error(message){$('city-replan-error').hidden=false;$('city-replan-error').textContent=message;$('city-recalculate').disabled=true;}
  if(!plan||!allocation||saved.p1CreatedAt!==allocation.createdAt||!plan.verifiedRouteConstraints||!plan.p0BoundSatisfied){
    error('保存した輸送経路が見つかりません。物資輸送経路で計算し直してください。');return;
  }
  if(flow&&(flow.p1CreatedAt!==allocation.createdAt||flow.round!==period)){
    error('この計画は既に次回へ更新されています。物資輸送経路から開き直してください。');return;
  }
  const routes=(plan.routes||[]).filter(q=>q.round===1);
  const byHub=[0,0],quantityByShelter=new Map();
  for(const r of routes){
    if(![0,1].includes(r.hub)){error('配送拠点データが不正です。');return;}
    byHub[r.hub]+=r.kits;
    for(const stop of r.stops||[])quantityByShelter.set(stop.name,(quantityByShelter.get(stop.name)||0)+stop.kits);
  }
  const remains=[0,1].map(i=>Number(plan.hubStockKits?.[i])-byHub[i]);
  if(remains.some(x=>!Number.isSafeInteger(x)||x<0)){error('拠点在庫を確認してください。');return;}
  const total=byHub[0]+byHub[1],plannedMinutes=Math.max(0,...routes.map(r=>Number(r.timeMin)||0));
  $('city-round-heading').textContent=`第${period}回の輸送計画`;
  $('city-round-delivered').textContent=`${fmt(total)} 人日分`;
  $('city-round-stock').textContent=`${fmt(remains[0]+remains[1])} 人日分`;
  $('city-round-remaining').textContent=`${Math.max(0,Number(plan.maxRounds)-1)} 回`;
  $('city-round-hub-rows').innerHTML=['北部拠点','南部拠点'].map((h,i)=>`<tr><td>${h}</td><td>${fmt(byHub[i])}</td><td>${fmt(remains[i])}</td></tr>`).join('');
  const futureRounds=Math.max(0,Number(plan.maxRounds)-1);
  $('city-extra-rounds').value=String(Math.max(1,futureRounds));
  $('city-replan-delta').value=String(sessionStorage.getItem('p2DeltaF1')||'0.02');
  $('city-extra-rounds').parentElement.hidden=futureRounds>0;
  const history=get('citySimHistory')||[];
  if(history.length){$('city-round-history').hidden=false;$('city-round-history-body').innerHTML=history.map(h=>`<tr><td>第${h.period}回</td><td>${escape(window.CityPriority?.labels?.[h.priority]||h.priority||'—')}</td><td>${fmt(h.deliveredKits)} 人日分</td><td>${fmt(h.plannedMinutes)}分</td></tr>`).join('');}

  $('city-recalculate').addEventListener('click',async()=>{
    const btn=$('city-recalculate'),status=$('city-replan-status');
    const additions=['city-supp-north','city-supp-south'].map(id=>Number($(id).value));
    const delta=Number($('city-replan-delta').value), extra=Number($('city-extra-rounds').value);
    if(additions.some(v=>!Number.isSafeInteger(v)||v<0||v>10000000)) {status.textContent='追加補給量は0以上の整数を入力してください。';return;}
    if(!Number.isFinite(delta)||delta<0||delta>10){status.textContent='許容幅Δは0以上10以下で指定してください。';return;}
    if(futureRounds===0&&(!Number.isSafeInteger(extra)||extra<1||extra>50)){status.textContent='次回の配送可能回数を入力してください。';return;}
    btn.disabled=true;status.textContent='第1回配送計画を反映して再配分を準備しています。';
    try{
      const response=await fetch('/api/rolling-simulate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({plan:{...plan,p2Alternatives:undefined}})});
      const state=await response.json();if(!response.ok)throw Error(state?.error||'再配分の更新に失敗しました。');
      if(!state.scenarioOnly)throw Error('試算の確認情報がありません。');
      const list=get('shelterData');if(!Array.isArray(list)||!list.length)throw Error('避難所の標準データがありません。');
      const byName=new Map(list.map(s=>[s.name,s]));
      for(const row of state.shelters){
        const fac=byName.get(row.name);if(!fac)throw Error('避難所データが一致しません：'+row.name);
        const rice=Number(fac.stock?.retortRice),water=Number(fac.stock?.water500ml);
        if(!Number.isSafeInteger(rice)||!Number.isSafeInteger(water)||Math.min(Math.floor(rice/3),Math.floor(water/6))!==row.stockBeforeKits)
          throw Error('避難所の在庫が計算時と一致しません：'+row.name);
      }
      const updated=list.map(s=>({...s,stock:{...s.stock}}));
      const m=new Map(updated.map(s=>[s.name,s]));
      for(const row of state.shelters){
        const fac=m.get(row.name);
        fac.stock.retortRice+=row.actualKits*3;fac.stock.water500ml+=row.actualKits*6;
        if(row.visited)fac.simulatedVisited=true;
      }
      const nextStocks=state.remainingHubStockKits.map((v,i)=>v+additions[i]);
      const nextRounds=futureRounds>0?futureRounds:extra;
      const oldSettings=get('p1DeliverySettings');if(!oldSettings)throw Error('配送・積込条件を確認してください。');
      const nextPeriod=period+1;
      const h=[...history,{period,priority:plan.citySelectedPriority||saved.priority||'time',candidateId:plan.candidateId,
        deliveredKits:state.actualKits,byHub:state.actualByHub,remainingStockKits:state.remainingHubStockKits,
        additions,afterReplenishment:nextStocks,plannedMinutes,routes:JSON.parse(JSON.stringify(routes)),
        quantities:state.shelters.map(s=>({name:s.name,plannedKits:s.actualKits}))}];
      const updates={shelterData:updated,currentHubSupply:{totalKg:String(nextStocks.reduce((a,b)=>a+b,0)),unit:'kit'},
        p1DeliverySettings:{...oldSettings,trips:nextRounds},
        rollingProgress:{period:nextPeriod,remainingRounds:nextRounds,hubStocks:nextStocks,replenishmentKits:additions,usedMinutes:state.usedMinutes,
          remainingTotalMinutes:futureRounds>0?state.remainingTotalMinutes:null,confirmedAt:new Date().toISOString(),simulated:true},
        citySimHistory:h};
      const prev=new Map(Object.keys(updates).map(k=>[k,sessionStorage.getItem(k)]));
      try{for(const [k,v] of Object.entries(updates))sessionStorage.setItem(k,JSON.stringify(v));}
      catch(e){for(const [k,v] of prev){if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}throw e;}
      sessionStorage.setItem('cityPlanPriority',window.CityPriority?.get()||'time');
      sessionStorage.setItem('p2DeltaF1',String(delta));
      sessionStorage.setItem('suitaProgressMax','3');
      ['allocationPlan','p0Result','p2Result','p0SolveSettings','planConditions','cityPendingReplan','nearbyDeliveryPlan'].forEach(key=>sessionStorage.removeItem(key));
      status.textContent=`追加補給を反映しました。第${nextPeriod}回の配分条件を設定します。`;
      location.assign('/allocation');
    }catch(e){btn.disabled=false;status.textContent='再配分できません：'+(e?.message||String(e));status.classList.add('error');}
  });
})();