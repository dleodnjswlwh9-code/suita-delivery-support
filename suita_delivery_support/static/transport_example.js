(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = $('transport-example');
  if (!root) return;
  const escapeHTML = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = (v, places = 1) => Number(v).toFixed(places).replace(/\.0+$/, '');
  const presets = {demand:[20,10,10,10],xy:[[1,2],[4,1],[2,5],[5,4]],stock:18,capacity:6};
  let excelData = null;
  let state = null, result = null, job = null, previousJob = null, selected = null;
  let busy = false, confirmed = false, step = 0, manualSelection = false;
  function setStatus(message = '', error = false) {
    $('ex-status').textContent = message;
    $('ex-status').className = error ? 'error' : '';
  }
  function show(n) {
    if (n > 0 && !result) return;
    if (confirmed && n < 3) return;
    step = n;
    root.querySelectorAll('[data-panel]').forEach(el => {el.hidden = Number(el.dataset.panel) !== n;});
    root.querySelectorAll('[data-step]').forEach(el => {
      el.disabled = busy || (Number(el.dataset.step) > 0 && !result) || (confirmed && Number(el.dataset.step) < 3);
      el.classList.toggle('is-current', Number(el.dataset.step) === n);
      if (Number(el.dataset.step) === n) el.setAttribute('aria-current', 'step');
      else el.removeAttribute('aria-current');
    });
  }
  function metrics(id, entries) {
    $(id).innerHTML = entries.map(([label, value]) => `<div><small>${escapeHTML(label)}</small><b>${escapeHTML(value)}</b></div>`).join('');
  }
  function drawMap(id,routes=[]) {
    const xy=[[0,0],...(state ? state.shelters.map(r=>[r.x,r.y]) : (excelData?.xy || presets.xy))];
    const xs=xy.map(p=>p[0]),ys=xy.map(p=>p[1]);
    const loX=Math.min(...xs,0),hiX=Math.max(...xs,6),loY=Math.min(...ys,0),hiY=Math.max(...ys,6);
    const left=72,top=45,w=365,h=224;
    const pt=(p)=>[left+(p[0]-loX)/Math.max(1,hiX-loX)*w,top+h-(p[1]-loY)/Math.max(1,hiY-loY)*h];
    const palette={1:'#C04442',2:'#165FA7'};
    let svg=`<defs><marker id="ex-arrow-red" markerWidth="8" markerHeight="8" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7Z" fill="${palette[1]}"/></marker><marker id="ex-arrow-blue" markerWidth="8" markerHeight="8" refX="6" refY="3.5" orient="auto"><path d="M0,0 L7,3.5 L0,7Z" fill="${palette[2]}"/></marker></defs>`;
    for(let i=0;i<=6;i++){
      const x=left+i*w/6,y=top+i*h/6;
      svg+=`<path d="M${x.toFixed(1)} ${top}V${top+h} M${left} ${y.toFixed(1)}H${left+w}" stroke="#D5E0E9" stroke-width="1"/>`;
    }
    svg+=`<rect x="${left}" y="${top}" width="${w}" height="${h}" fill="none" stroke="#9AADC1" stroke-width="1.2"/>`;
    for(const route of routes){
      const stops=[0,...route.stops.map(s=>s.id),0];
      const points=stops.map(k=>pt(xy[k]));
      for(let i=1;i<points.length;i++){
        const a=points[i-1],b=points[i];
        // Manhattan-layout schematic consistent with the conceptual grid. The
        // authoritative travel time is always the imported Excel matrix.
        const offset=route.truck===1?-5.5:5.5;
        const start=[a[0]+offset,a[1]+offset],end=[b[0]+offset,b[1]+offset];
        const elbow=route.truck===1?[end[0],start[1]]:[start[0],end[1]];
        const len=Math.hypot(end[0]-elbow[0],end[1]-elbow[1]);
        const trimmed=len>20?[end[0]-(end[0]-elbow[0])*16/len,end[1]-(end[1]-elbow[1])*16/len]:end;
        const d=`M${start.map(v=>v.toFixed(1)).join(',')} L${elbow.map(v=>v.toFixed(1)).join(',')} L${trimmed.map(v=>v.toFixed(1)).join(',')}`;
        svg+=`<path d="${d}" fill="none" stroke="${palette[route.truck]}" stroke-width="3.3" stroke-linejoin="round" stroke-linecap="round" marker-end="url(#ex-arrow-${route.truck===1?'red':'blue'})" ${route.truck===2?'stroke-dasharray="7 5"':''}/>`;
      }
    }
    xy.forEach((coord,i)=>{
      const [x,y]=pt(coord),hub=!i;
      if(hub){svg+=`<rect x="${x-19}" y="${y-17}" width="38" height="34" rx="8" fill="#164D71" stroke="#082A42" stroke-width="2"/>`;}
      else{svg+=`<circle cx="${x}" cy="${y}" r="18" fill="#fff" stroke="#164D71" stroke-width="2.5"/>`;}
      svg+=`<text x="${x}" y="${y+5}" fill="${hub?'white':'#163E5D'}" text-anchor="middle" font-size="14" font-weight="800">${hub?'拠':i}</text>`;
    });
    svg+=`<text x="${left}" y="295" font-size="12" fill="#355674">所要時間：入力Excelの移動時間表による推計</text>`;
    svg+=`<text x="${left}" y="313" font-size="12" fill="#355674">経路の線は模式図（実道路ではありません）</text>`;
    $(id).setAttribute('viewBox','0 0 520 330');$(id).innerHTML=svg;
  }
  function shelters() {
    return state ? state.shelters : (excelData?.demand ?? presets.demand).map((d,i) => ({id:i+1,name:`避難所${i+1}`,demand:d,received:0,gamma:excelData?.gamma?.[i] ?? 1}));
  }
  function renderInputs() {
    const rows = shelters();
    $('ex-stock').value = state ? state.hubs[0].stock : (excelData?.stock ?? presets.stock);
    $('ex-capacity').value = state ? state.hubs[0].vehicles[0].capacity : (excelData?.capacity ?? presets.capacity);
    $('ex-capacity2').value = state ? (state.vehicleCapacities?.[1] ?? presets.capacity) : (excelData?.capacity2 ?? presets.capacity);
    $('ex-rounds').value = state ? state.rounds : (excelData?.rounds ?? 3);
    $('ex-target').value = state ? Number((state.target*100).toFixed(5)) : (excelData ? Number((excelData.target*100).toFixed(5)) : 50);
    $('ex-delta').value = state ? state.delta : (excelData?.delta ?? 0.02);
    $('ex-min-visit').value=state ? state.minVisit : (excelData?.minVisit ?? 1);
    $('ex-shelters').innerHTML = rows.map(r => `<tr><td>${escapeHTML(r.name)}</td><td><input id="ex-d-${r.id}" type="number" min="1" max="1000" step="1" value="${r.demand}" aria-label="${escapeHTML(r.name)}の必要量"></td><td>${r.received}</td><td><input class="ex-urgency" id="ex-g-${r.id}" type="number" inputmode="decimal" min="0.001" max="100" step="any" value="${Number(r.gamma ?? 1)}" aria-label="${escapeHTML(r.name)}の緊急度"></td></tr>`).join('');
    for (const id of ['ex-stock','ex-capacity','ex-capacity2','ex-rounds','ex-min-visit']) $(''+id).disabled = !!state || busy;
    $('ex-state-label').textContent = `第${state ? state.round : 1}回配送前｜拠点在庫 ${$('ex-stock').value}箱`;
    drawMap('ex-input-map');
  }
  function readNumber(id) {
    const input = $(id);
    if (!input.checkValidity() || !input.value.trim()) throw Error(`${input.getAttribute('aria-label') || input.closest('label')?.textContent.trim() || '入力値'}を確認してください。`);
    return Number(input.value);
  }
  function payload() {
    const rows = shelters();
    return {
      mode:'four', previousJob, stock:readNumber('ex-stock'),
      capacity:readNumber('ex-capacity'), capacity2:readNumber('ex-capacity2'), rounds:readNumber('ex-rounds'),
      target:readNumber('ex-target')/100,
      demand:rows.map(r => readNumber(`ex-d-${r.id}`)),
      gamma:rows.map(r => readNumber(`ex-g-${r.id}`)),
      minVisit:readNumber('ex-min-visit'), delta:readNumber('ex-delta'), keep:true, compute:'auto',
      ...(excelData ? {boxUnits:excelData.boxUnits,rho:excelData.rho,xy:excelData.xy,travel:excelData.travel,sigma0:excelData.sigma0,beta:excelData.beta,received:excelData.received} : {})
    };
  }
  async function api(path, data) {
    let response;
    try {
      response = await fetch(path, data === undefined ? {} : {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
    } catch (_) { throw Error('サーバーに接続できません。通信状況を確認してください。'); }
    let answer;
    try { answer = await response.json(); }
    catch (_) { throw Error(`計算結果を読み取れませんでした（HTTP ${response.status}）。`); }
    if (!response.ok) throw Error(answer.error || '計算に失敗しました。');
    return answer;
  }
  function setBusy(value) {
    busy = value;
    root.querySelectorAll('button:not([data-step])').forEach(b => {b.disabled = value;});
    root.querySelectorAll('input,select').forEach(el => {
      if (value) {el.dataset.beforeBusy = String(el.disabled);el.disabled = true;}
      else if (el.dataset.beforeBusy !== undefined) {el.disabled = el.dataset.beforeBusy === 'true';delete el.dataset.beforeBusy;}
    });
    show(step);
  }
  function chooseByPriority() {
    const front=result?.front||[];
    if (!front.length) return null;
    const fastest=Math.min(...front.map(p=>p.f2));
    const mode=$('ex-priority').value;
    if (mode==='time')return [...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0].id;
    if (mode==='urgency')return [...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0].id;
    return front.filter(p=>p.f2<=fastest+15+1e-8).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0].id;
  }
  function selectionReason(p) {
    const mode=$('ex-priority').value,front=result.front;
    if(manualSelection)return `候補一覧から案${p.id}を手動で選択しました。配分公平性の許容幅Δ=${number(readNumber('ex-delta'),2)}を守り、配送${p.total}箱・約${number(p.f2)}分・途中不足度${number(p.f3,3)}の計画です。`;
    const minTime=Math.min(...front.map(q=>q.f2));
    const reasons={time:`配送時間を優先：所要時間が最短の${number(p.f2)}分の計画を採用します。`,
      urgency:`早期供給を優先：途中の不足（緊急度による重み付け）が最も小さい計画を採用します。`,
      balance:`両立基準：最短${number(minTime)}分から15分以内の候補のうち、途中の不足が最も小さい計画を採用します。`};
    return `配分の公平性はΔ=${number(readNumber('ex-delta'),2)}で許容範囲を設定します。${reasons[mode]} 候補${front.length}案から案${p.id}を選択（${p.total}箱・${number(p.f2)}分）。最終的な採用案は一覧から変更できます。`;
  }
  function plan() {return result?.front.find(p => p.id === selected) || null;}
  function firstRoundStops(p) {return p.routes.filter(r => r.round === result.round).flatMap(r => r.stops);}

  async function run() {
    if (busy) return;
    try {
      const data = payload();
      result = null; confirmed = false; manualSelection = false;
      setBusy(true); setStatus('配送計画を計算しています…');
      const start = await api('/api/transport-example/plan',data);
      job = start.jobId;
      let response;
      for (let i=0;i<240;i++) {
        response = await api('/api/p2-job/'+encodeURIComponent(job));
        if (response.status !== 'working') break;
        await new Promise(resolve => setTimeout(resolve,750));
      }
      if (!response || response.status !== 'done') throw Error(response?.error || '計算を完了できませんでした。');
      result = response.result;
      selected = chooseByPriority() ?? (result.front[0]?.id);
      if (selected == null) throw Error('条件を満たす配送計画がありません。');
      renderResults(); setStatus('配送計画を作成しました。'); show(1);
    } catch (err) {setStatus(err.message,true);show(0);}
    finally {setBusy(false);}
  }
  function renderResults() {
    $('ex-route-round').innerHTML = Array.from({length:result.remainingRounds},(_,i)=>`<option value="${result.round+i}">第${result.round+i}回</option>`).join('');
    $('ex-truck').value = 'all';
    $('ex-choice-box').hidden = result.front.length <= 1;
    $('ex-choice').innerHTML = result.front.map(p => `<option value="${p.id}">案${p.id}（${p.total}箱・約${number(p.f2)}分）${p.id === chooseByPriority()?'｜選択基準による推奨':''}</option>`).join('');
    $('ex-choice').value = String(selected);
    renderHistory();renderSelected();
  }
  function renderSelected() {
    const p = plan(); if (!p) return;
    $('ex-choice-reason').textContent=selectionReason(p);
    $('ex-candidate-table').innerHTML=result.front.map(q=>`<tr class="${q.id===selected?'is-selected':''}"><td>案${q.id}</td><td>${q.total}箱</td><td>約${number(q.f2)}分</td><td>${number(q.f3,3)}</td><td><button type="button" data-select-plan="${q.id}" aria-label="案${q.id}を選択">${q.id===selected?'選択中':'選択'}</button></td></tr>`).join('');
    $('ex-candidate-table').querySelectorAll('[data-select-plan]').forEach(btn=>btn.addEventListener('click',()=>{manualSelection=true;selected=Number(btn.dataset.selectPlan);$('ex-choice').value=String(selected);renderSelected();}));
    const r = result;
    const current = firstRoundStops(p);
    const firstTotal = current.reduce((sum,stop)=>sum+stop.qty,0);
    const overallNeed = r.shelters.reduce((sum,s)=>sum+s.demand,0);
    const already = r.shelters.reduce((sum,s)=>sum+s.received,0);
    const overallDelivered = already + p.total;
    metrics('ex-alloc-metrics',[
      ['総必要量',`${overallNeed}箱`], ['計画配送量',`${p.total}箱`],
      ['今回配送量',`${firstTotal}箱`], ['計画後不足量',`${Math.max(0,overallNeed-overallDelivered)}箱`]
    ]);
    $('ex-alloc').innerHTML = r.shelters.map((s,i) => {
      const now = current.filter(stop => stop.id === s.id).reduce((sum,stop)=>sum+stop.qty,0);
      const total = p.finalAllocation[i];
      const percentage = 100*total/s.demand;
      return `<tr><td>${escapeHTML(s.name)}</td><td>${s.demand}箱</td><td>${now}箱</td><td>${p.allocation[i]}箱</td><td>${number(percentage)}%<div class="ex-progress" aria-hidden="true"><span style="width:${Math.min(100,Math.max(0,percentage))}%"></span></div></td></tr>`;
    }).join('');
    metrics('ex-route-metrics',[
      ['総配送量',`${p.total}箱`],
      ['合計所要時間',`約${number(p.roundTimes.reduce((sum,v)=>sum+v,0))}分`,'各回は車両がすべて帰着するまでの時間で、全配送回の所要時間は各回の合計です（仮想格子による推定）。']
    ]);
    renderRoutes();
    $('ex-simulate').textContent = `第${r.round}回配送後の再配分へ`;
  }
  function renderRoutes() {
    const p = plan(); if (!p) return;
    const round = Number($('ex-route-round').value),truck=$('ex-truck').value;
    const perRound = Array.from({length:result.remainingRounds},(_,i)=>{
      const n=result.round+i;
      const rs=p.routes.filter(rt=>rt.round===n);
      return {round:n,qty:rs.reduce((sum,rt)=>sum+rt.total,0),time:p.roundTimes[i]||0};
    });
    $('ex-round-summary').innerHTML = perRound.map(item=>`<button type="button" data-route-round="${item.round}" class="${item.round===round?'is-selected':''}" aria-pressed="${item.round===round}"><strong>第${item.round}回配送</strong><b>約${number(item.time)}分</b><small>配送量 ${item.qty}箱</small></button>`).join('');
    $('ex-round-summary').querySelectorAll('[data-route-round]').forEach(b=>b.addEventListener('click',()=>{
      $('ex-route-round').value=b.dataset.routeRound;renderRoutes();
    }));
    const routes = p.routes.filter(route=>route.round === round && (truck==='all'||route.truck===Number(truck)));
    $('ex-routes').innerHTML = routes.length ? routes.map(route=>`<div class="ex-vehicle-card"><div class="ex-vehicle-head"><i class="ex-color-dot ex-dot-${route.truck}" aria-hidden="true"></i><strong>車両${route.truck}</strong><span>${route.total}箱</span><span>約${number(route.minutes)}分</span></div><div class="ex-vehicle-stops">拠点 → ${route.stops.map(stop=>`<b>${escapeHTML(stop.name)}（${stop.qty}箱）</b>`).join(' → ')} → 拠点</div></div>`).join('') : '<div class="ex-vehicle-card">この回の配送経路はありません。</div>';
    drawMap('ex-route-map',routes);
  }
  function renderHistory() {
    const list = state?.history || [];
    $('ex-history').hidden = !list.length;
    $('ex-history-body').innerHTML = list.map(entry=>`<tr><td>第${entry.round}回</td><td>${entry.actual}箱</td><td>${entry.replenishment}箱</td><td>${entry.stock}箱</td><td>${number(entry.minutes)}分</td></tr>`).join('');
  }
  async function simulateDelivery() {
    // Operator A is a planning demonstration. Treat the currently selected
    // plan's first outstanding round as completed AS PLANNED (not observed actuals).
    // The backend's existing rolling model remains the single source of truth.
    if (busy || !plan()) return;
    if (confirmed) { show(3); return; }
    try {
      const p = plan(), r = result;
      const quantities = {};
      firstRoundStops(p).forEach(stop => {
        const key = String(stop.id);
        quantities[key] = (quantities[key] || 0) + stop.qty;
      });
      const data = {jobId:job,id:selected,actual:quantities,minutes:p.roundTimes[0],
        reason:'例題：計画どおり配送したと仮定'};
      setBusy(true); setStatus(`第${r.round}回配送後の状態を計算しています…`);
      const nextState = await api('/api/transport-example/advance',data);
      state = nextState; previousJob = job; confirmed = true;
      $('ex-state-label').textContent = state.rounds>0 ?
        `第${state.round}回配送前｜拠点在庫 ${state.hubs[0].stock}箱` :
        `第${state.round-1}回配送終了｜拠点在庫 ${state.hubs[0].stock}箱`;
      renderHistory();
      const last = state.history.at(-1);
      $('ex-simulation-note').textContent = `第${last.round}回配送を計画どおり実施したと仮定しています。`;
      const received = state.shelters.reduce((sum,s)=>sum+s.received,0);
      const need = state.shelters.reduce((sum,s)=>sum+s.demand,0);
      metrics('ex-after-metrics',[
        ['累計供給量',`${received}箱`],
        ['残存在庫',`${state.hubs[0].stock}箱`],
        ['残りの必要量',`${Math.max(0,need-received)}箱`]
      ]);
      const remaining = state.shelters.some(s => s.demand-s.received >= state.minVisit);
      $('ex-replan-controls').hidden = !remaining;
      $('ex-extra-rounds-wrap').hidden = state.rounds>0;
      $('ex-replenishment').value = '0';
      $('ex-extra-rounds').value = '2';
      $('ex-next-note').textContent = !remaining ? 'すべての避難所の必要量を満たしました。' :
        state.rounds>0 ? `残りの配送可能回数：${state.rounds}回` :
        '残りの配送可能回数：0回。追加配送回数を設定してください。';
      setStatus('');
      show(3);
    } catch (err) { setStatus(err.message,true); }
    finally {setBusy(false);}
  }
  async function replenishAndReplan() {
    if (busy || !confirmed || !state) return;
    try {
      const payload={jobId:previousJob,replenishment:readNumber('ex-replenishment')};
      if(state.rounds===0) payload.extraRounds=readNumber('ex-extra-rounds');
      setBusy(true);
      const updated=await api('/api/transport-example/replenish',payload);
      state=updated;
      renderHistory();
      result=null;selected=null;confirmed=false;
      renderInputs();
      show(0);
      setStatus('追加補給を反映し、次の配分を計算します。');
    } catch (err) { setStatus(err.message,true); }
    finally {setBusy(false);}
    if (!confirmed && state && !result) await run();
  }
  function reset() {
    if (busy) return;
    state=null;result=null;job=null;previousJob=null;selected=null;confirmed=false;excelData=null;manualSelection=false;
    $('ex-excel-file').value='';$('ex-excel-status').textContent='標準例題：避難所4か所・車両2台';
    renderInputs();show(0);setStatus();
  }
  root.querySelectorAll('[data-step],[data-go]').forEach(button => button.addEventListener('click', () => {
    if (busy) return;
    const target = Number(button.dataset.step ?? button.dataset.go);
    if (confirmed && target < 3) return;
    if (target === 3 && !confirmed) {simulateDelivery();return;}
    show(target);
    if (target === 2) renderRoutes();
  }));
  $('ex-excel-import').addEventListener('click',async()=>{
    if(busy||state)return;
    const file=$('ex-excel-file').files[0];
    if(!file){setStatus('Excelファイルを選択してください。',true);return;}
    if(file.size>2_000_000){setStatus('2MB以下のExcelファイルを選択してください。',true);return;}
    try{
      setBusy(true);setStatus('Excelデータを検証しています…');
      const form=new FormData();form.append('file',file);
      const response=await fetch('/api/transport-example/import',{method:'POST',body:form});
      const answer=await response.json();
      if(!response.ok)throw Error(answer.error||'Excelファイルを確認してください。');
      excelData=answer.settings;result=null;selected=null;
      renderInputs();
      $('ex-excel-status').textContent=`読込済：避難所4か所・在庫${excelData.stock}箱・車両2台`;setStatus('Excelの設定を反映しました。');show(0);
    }catch(err){setStatus(err.message,true);}
    finally{setBusy(false);}
  });
  $('ex-priority').addEventListener('change',()=>{if(result&&!confirmed){manualSelection=false;selected=chooseByPriority();renderResults();}});
  $('ex-reset').addEventListener('click',reset);
  $('ex-run').addEventListener('click',run);
  $('ex-choice').addEventListener('change',()=>{
    manualSelection = true;selected = Number($('ex-choice').value);
    renderSelected();
  });
  $('ex-route-round').addEventListener('change',renderRoutes);
  $('ex-truck').addEventListener('change',renderRoutes);
  $('ex-replan').addEventListener('click',replenishAndReplan);
  root.querySelector('[data-panel="0"]').addEventListener('input',()=>{
    if (result && !confirmed && !busy) {
      result=null;selected=null;
      show(0);setStatus('条件が変わりました。もう一度計算してください。');
    }
  });
  reset();
})();
