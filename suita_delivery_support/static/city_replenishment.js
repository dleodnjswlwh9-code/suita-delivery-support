(()=>{
 'use strict';
 const $=id=>document.getElementById(id),get=k=>{try{return JSON.parse(sessionStorage.getItem(k)||'null')}catch{return null}};
 const fmt=n=>Number(n).toLocaleString('ja-JP',{maximumFractionDigits:1});
 const escape=s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;');
 const saved=get('p2Result'),allocation=get('allocationPlan'),previous=get('rollingProgress'),flow=get('cityPendingReplan');
 const plan=saved?.result,periodStart=Number(previous?.period||1),history=get('citySimHistory')||[];
 let cutoff=1;
 function error(message){$('city-replan-error').hidden=false;$('city-replan-error').textContent=message;$('city-recalculate').disabled=true;}
 if(!plan||!allocation||saved.p1CreatedAt!==allocation.createdAt||!plan.verifiedRouteConstraints||!plan.p0BoundSatisfied||plan.allocationPolicy!=='target_first'||!plan.excessConstraintVerified){
   error('保存した輸送経路が見つかりません　物資輸送経路で計算し直してください');return;
 }
 if(flow&&(flow.p1CreatedAt!==allocation.createdAt||
      (flow.candidateId!==undefined&&flow.candidateId!==plan.candidateId)||
      (flow.periodStart!==undefined&&flow.periodStart!==periodStart))){
   error('選択した計画が更新されています　物資輸送経路から選び直してください');return;
 }
 const R=Number(plan.maxRounds),hubStocks=plan.hubStockKits;
 if(!Number.isSafeInteger(R)||R<1||R>50||!Array.isArray(hubStocks)||hubStocks.length!==2||hubStocks.some(v=>!Number.isSafeInteger(v)||v<0)){
   error('保存した配送回数・拠点在庫を確認してください');return;
 }
 // Fleet availability is a rolling input for the real city only.
 // The current city allocation/dispatch workflow uses 2t trucks.
 const oldFleetSettings=get('p1DeliverySettings');
 const currentFleet=Number(oldFleetSettings?.t2),fleetInput=$('city-fleet-change');
 if(!Number.isInteger(currentFleet)||currentFleet<1||currentFleet>50||
    currentFleet!==Number(plan.trucksConfigured)||Number(oldFleetSettings?.t4||0)!==0){
    error('保存した2t車両台数が輸送計画と一致しません　配送条件を確認してください');return;
 }
 fleetInput.min=String(1-currentFleet);fleetInput.max=String(50-currentFleet);
 function nextFleetCount(){
   const change=Number(fleetInput.value),next=currentFleet+change;
   if(fleetInput.value.trim()===''||!Number.isSafeInteger(change)||next<1||next>50)
     throw Error('車両増減数は変更後の車両数が1～50台になる整数で指定してください');
   return next;
 }
 function fleetPreview(){
   try{$('city-fleet-preview').textContent=`現在 ${currentFleet}台 → 次回 ${nextFleetCount()}台（2t）`;}
   catch(e){$('city-fleet-preview').textContent=e.message;}
 }
 fleetInput.addEventListener('input',fleetPreview);fleetPreview();
 const selector=$('city-replan-cutoff');
 for(let n=1;n<=R;n++){
   const option=document.createElement('option');option.value=String(n);
   const quantity=(plan.routes||[]).filter(r=>r.round===n).reduce((sum,r)=>sum+Number(r.kits||0),0);
   option.textContent=`第${periodStart+n-1}回終了後（${fmt(quantity)}人日分）`;
   selector.append(option);
 }
 const defaultCutoff=Number(flow?.round||1);
 cutoff=Number.isSafeInteger(defaultCutoff)&&defaultCutoff>=1&&defaultCutoff<=R?defaultCutoff:1;
 selector.value=String(cutoff);
 let futureRounds=R-cutoff;
 let plannedMinutes=0;
 const kind=$('city-replan-kind');const actualInputs=[];const actualHub=Array(plan.shelters.length).fill(null);const actualLimits=Array(plan.shelters.length).fill(0);
 for(const rt of plan.routes.filter(r=>r.round===1))for(const stop of rt.stops){actualLimits[stop.index]+=stop.kits;actualHub[stop.index]=rt.hub}
 for(const [i,r] of plan.shelters.entries()){const tr=document.createElement('tr'),n=document.createElement('td'),q=document.createElement('td'),v=document.createElement('td'),inp=document.createElement('input');n.textContent=r.name;q.textContent=String(actualLimits[i]);inp.type='number';inp.min=0;inp.max=actualLimits[i];inp.step=1;inp.value=actualLimits[i];inp.disabled=!actualLimits[i];inp.addEventListener('input',()=>{try{preview()}catch(e){$('city-replan-status').textContent=e.message}});v.append(inp);tr.append(n,q,v);$('city-actual-rows').append(tr);actualInputs.push(inp)}
 $('city-actual-minutes').value=Math.max(0,...plan.routes.filter(r=>r.round===1).map(r=>r.timeMin));
 function actualQuantities(){return actualInputs.map((x,i)=>{const q=Number(x.value);if(x.value===''||!Number.isSafeInteger(q)||q<0||q>actualLimits[i])throw Error('実配送量は計画量以下の整数で指定してください');return q})}
 kind.addEventListener('change',()=>{const actual=kind.value==='actual';$('city-actual-panel').hidden=!actual;selector.disabled=actual;if(actual)selector.value='1';try{preview()}catch(e){$('city-replan-status').textContent=e.message}});
 function routesThrough(n){return (plan.routes||[]).filter(r=>r.round<=n);}
 function byHubFor(n){
   const hub=[0,0];if(kind.value==='actual'){actualQuantities().forEach((q,i)=>{if(q)hub[actualHub[i]]+=q});return hub;}for(const r of routesThrough(n)){
      if(![0,1].includes(r.hub))throw Error('配送拠点データが不正です');
      hub[r.hub]+=Number(r.kits||0);
   }return hub;
 }
 function updateSupplyGraph(remaining,physical){
   const svg=$('city-stock-chart'),note=$('city-stock-chart-note');
   if(!svg||!note)return;
   const additions=['city-supp-north','city-supp-south'].map(id=>Number($(id)?.value||0));
   if(additions.some(v=>!Number.isSafeInteger(v)||v<0||v>10000000)){
     svg.innerHTML='';note.textContent='追加補給量は0以上の整数で入力してください';return;
   }
   const totals=remaining.map((v,i)=>v+additions[i]);
   const highest=Math.max(1,...totals);
   const scaleMax=Math.max(50,Math.ceil(highest/50)*50);
   const top=52,bottom=250,available=bottom-top;
   const barWidth=152,centers=[242,660];
   const yFor=v=>Math.max(0,v/scaleMax*available);
   let out='<rect width="900" height="310" fill="#fff" />';
   [0,.5,1].forEach(t=>{
     const y=bottom-t*available;
     out+=`<line x1="95" y1="${y}" x2="815" y2="${y}" stroke="#d1d9dd" stroke-width="1.3" />`;
     out+=`<text x="78" y="${y+6}" text-anchor="end" fill="#111" font-size="17">${fmt(scaleMax*t)}</text>`;
   });
   out+='<line x1="95" y1="250" x2="815" y2="250" stroke="#29343d" stroke-width="2" />';
   centers.forEach((center,i)=>{
     const residualHeight=yFor(remaining[i]);
     const addedHeight=yFor(additions[i]);
     const x=center-barWidth/2;
     if(residualHeight>0)out+=`<rect x="${x}" y="${bottom-residualHeight}" width="${barWidth}" height="${residualHeight}" fill="#3477ad" rx="3" />`;
     if(addedHeight>0)out+=`<rect x="${x}" y="${bottom-residualHeight-addedHeight}" width="${barWidth}" height="${addedHeight}" fill="#3c956b" rx="3" />`;
     const totalY=Math.max(25,bottom-residualHeight-addedHeight-12);
     out+=`<text x="${center}" y="${totalY}" fill="#111" text-anchor="middle" font-size="24" font-weight="700">${fmt(totals[i])}</text>`;
     out+=`<text x="${center}" y="281" text-anchor="middle" fill="#111" font-size="21">${i===0?'北部拠点':'南部拠点'}</text>`;
   });
   svg.innerHTML=out;
   note.textContent=`第${physical}回終了後の残量 ${fmt(remaining[0]+remaining[1])}人日分 ＋ 追加補給 ${fmt(additions[0]+additions[1])}人日分 ＝ 次回の利用可能量 ${fmt(totals[0]+totals[1])}人日分`;
 }
 function preview(){
   cutoff=Number(selector.value);futureRounds=R-cutoff;
   const routes=routesThrough(cutoff),byHub=byHubFor(cutoff);
   const remain=hubStocks.map((v,h)=>v-byHub[h]);
   if(remain.some(x=>x<0))throw Error('拠点在庫量を超える計画です');
   const total=byHub[0]+byHub[1];
   plannedMinutes=Array.from({length:cutoff},(_,j)=>Math.max(0,...(plan.routes||[]).filter(r=>r.round===j+1).map(r=>Number(r.timeMin)||0))).reduce((a,b)=>a+b,0);
   const physical=periodStart+cutoff-1;
   $('city-round-heading').textContent=`第${physical}回終了時点の輸送計画`;
   $('city-round-delivered').textContent=`${fmt(total)} 人日分`;
   $('city-round-stock').textContent=`${fmt(remain[0]+remain[1])} 人日分`;
   $('city-round-remaining').textContent=`${futureRounds} 回`;
   $('city-round-hub-rows').innerHTML=['北部拠点','南部拠点'].map((h,i)=>`<tr><td>${h}</td><td>${fmt(byHub[i])}</td><td>${fmt(remain[i])}</td></tr>`).join('');
   updateSupplyGraph(remain,physical);
   $('city-extra-rounds').parentElement.hidden=futureRounds>0;
   if(futureRounds>0)$('city-extra-rounds').value=String(futureRounds);
 }
 selector.addEventListener('change',()=>{try{preview()}catch(e){$('city-replan-status').textContent=e.message}});
 ['city-supp-north','city-supp-south'].forEach(id=>$(id).addEventListener('input',()=>{try{preview()}catch(e){$('city-replan-status').textContent=e.message}}));
 preview();
 $('city-replan-delta').value=String(sessionStorage.getItem('p2DeltaF1')||'0.02');
 if(history.length){
   $('city-round-history').hidden=false;
   $('city-round-history-body').innerHTML=history.map(h=>`<tr><td>第${h.period}回</td><td>${escape(window.CityPriority?.labels?.[h.priority]||h.priority||'—')}</td><td>${fmt(h.deliveredKits)} 人日分</td><td>${fmt(h.plannedMinutes)}分</td></tr>`).join('');
 }
 $('city-recalculate').addEventListener('click',async()=>{
   const btn=$('city-recalculate'),status=$('city-replan-status');
   const additions=['city-supp-north','city-supp-south'].map(id=>Number($(id).value));
   const delta=Number($('city-replan-delta').value),extra=Number($('city-extra-rounds').value);
   let nextFleet;try{nextFleet=nextFleetCount();}catch(e){status.textContent=e.message;return;}
   if(additions.some(v=>!Number.isSafeInteger(v)||v<0||v>10000000)) {status.textContent='追加補給量は0以上の整数を入力してください';return;}
   if(!Number.isFinite(delta)||delta<0||delta>10){status.textContent='許容幅Δは0以上10以下で指定してください';return;}
   if(futureRounds===0&&(!Number.isSafeInteger(extra)||extra<1||extra>50)){status.textContent='次回の配送可能回数を入力してください';return;}
   let actualKits=null;let actualMinutes=null;const actualMode=kind.value==='actual';
   if(actualMode){try{actualKits=actualQuantities();actualMinutes=Number($('city-actual-minutes').value);if($('city-actual-minutes').value===''||!Number.isFinite(actualMinutes)||actualMinutes<0)throw Error('実際の所要時間を入力してください')}catch(e){status.textContent=e.message;return;}}
   const nextStocksPreview=hubStocks.reduce((a,b)=>a+b,0)-byHubFor(cutoff).reduce((a,b)=>a+b,0)+additions[0]+additions[1];
   if(nextStocksPreview<=0){status.textContent='拠点残量が0です　次回の再配分には追加補給量を入力してください';return;}
   btn.disabled=true;fleetInput.disabled=true;status.textContent=`第${periodStart+cutoff-1}回終了時点までの配送量を検証中`;
   try{
     const response=await fetch(actualMode?'/api/rolling-confirm':'/api/rolling-simulate',{method:'POST',headers:{'Content-Type':'application/json'},
       body:JSON.stringify({plan:{...plan,p2Alternatives:undefined},round:cutoff,actualKits,actualMinutes})});
     const state=await response.json();if(!response.ok)throw Error(state?.error||'再配分の更新に失敗しました');
     if((!actualMode&&!state.scenarioOnly)||Number(state.round)!==cutoff||Number(state.remainingRounds)!==futureRounds)
       throw Error('試算の回次・検証情報が一致しません');
     const list=get('shelterData');if(!Array.isArray(list)||!list.length)throw Error('避難所の標準データがありません');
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
       if(row.visited){if(actualMode)fac.actualVisited=true;else fac.simulatedVisited=true;}
     }
     const nextStocks=state.remainingHubStockKits.map((v,i)=>v+additions[i]);
     const nextRounds=futureRounds>0?futureRounds:extra;
     const oldSettings=get('p1DeliverySettings');if(!oldSettings)throw Error('配送・積込条件を確認してください');
     const nextPeriod=periodStart+cutoff;
     const oldShelters=plan.shelters||[];
     const newHistory=[];
     for(let n=1;n<=cutoff;n++){
       const wave=(plan.routes||[]).filter(r=>r.round===n);
       const quantities=new Map();
       for(const r of wave)for(const stop of (r.stops||[])){
         quantities.set(stop.name,(quantities.get(stop.name)||0)+Number(stop.kits||0));
       }
       newHistory.push({period:periodStart+n-1,priority:plan.citySelectedPriority||saved.priority||'urgency',
         candidateId:plan.candidateId,deliveredKits:actualMode?state.actualKits:wave.reduce((sum,r)=>sum+Number(r.kits||0),0),
         plannedMinutes:actualMode?state.usedMinutes:Math.max(0,...wave.map(r=>Number(r.timeMin)||0)),
         routes:JSON.parse(JSON.stringify(wave)),
         quantities:oldShelters.map(s=>({name:s.name,plannedKits:quantities.get(s.name)||0,...(actualMode?{actualKits:state.shelters.find(r=>r.name===s.name)?.actualKits||0}:{})})),
         excessConstraintObserved:state.excessConstraintObserved,confirmedAs:actualMode?'actual':'scenario-only'});
     }
     const h=[...history,...newHistory];
     const updates={shelterData:updated,currentHubSupply:{totalKg:String(nextStocks.reduce((a,b)=>a+b,0)),unit:'kit'},
       p1DeliverySettings:{...oldSettings,t2:nextFleet,t4:0,trips:nextRounds},
       rollingProgress:{period:nextPeriod,remainingRounds:nextRounds,hubStocks:nextStocks,replenishmentKits:additions,vehicleCount:nextFleet,vehicleChange:nextFleet-currentFleet,
         usedMinutes:state.usedMinutes,remainingTotalMinutes:futureRounds>0?state.remainingTotalMinutes:null,
         confirmedAt:new Date().toISOString(),simulated:!actualMode,excessConstraintObserved:state.excessConstraintObserved},citySimHistory:h};
     const prev=new Map(Object.keys(updates).map(k=>[k,sessionStorage.getItem(k)]));
     try{for(const [k,v] of Object.entries(updates))sessionStorage.setItem(k,JSON.stringify(v));}
     catch(e){for(const [k,v] of prev){if(v===null)sessionStorage.removeItem(k);else sessionStorage.setItem(k,v)}throw e;}
     sessionStorage.setItem('cityPlanPriorityV54',window.CityPriority?.get()||'urgency');
     sessionStorage.setItem('p2DeltaF1',String(delta));
     sessionStorage.setItem('suitaProgressMax','3');
     ['allocationPlan','p0Result','p2Result','p0SolveSettings','planConditions','cityPendingReplan','nearbyDeliveryPlan'].forEach(key=>sessionStorage.removeItem(key));
     status.textContent=`第${nextPeriod}回以降の配分条件を設定します`;
     location.assign('/allocation');
   }catch(e){btn.disabled=false;fleetInput.disabled=false;status.textContent='再配分できません：'+(e?.message||String(e));status.classList.add('error');}
 });
})();
