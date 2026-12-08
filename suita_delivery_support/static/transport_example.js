(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = $('transport-example');
  if (!root) return;
  const escapeHTML = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = (v, places = 1) => Number(v).toFixed(places).replace(/\.0+$/, '');
  const presets = {demand:[30,20,10,10,10,10],xy:[[2,1],[5,1],[1,4],[6,4],[2,7],[7,7]],stock:40,capacity:10};
  const defaultExcelData = JSON.parse($('ex-default-settings').textContent);
  let excelData = defaultExcelData;
  let state = null, result = null, job = null, previousJob = null, selected = null;
  let busy = false, confirmed = false, step = 0, historyFocus = null;
  let manualChoice=false;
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
  function drawMap(id,routes=[],siteDataOverride=null) {
    // Placement is driven by the uploaded/preloaded Excel coordinates, whereas
    // all route travel times are from the Excel travel-time matrix (not this SVG).
    const siteData = siteDataOverride || state?.shelters || shelters();
    const xy=[[0,0],...siteData.map((r,i)=>[r.x ?? excelData.xy[i][0],r.y ?? excelData.xy[i][1]])];
    const xx=xy.map(p=>p[0]),yy=xy.map(p=>p[1]);
    const xlo=Math.min(0,...xx),xhi=Math.max(7,...xx),ylo=Math.min(0,...yy),yhi=Math.max(7,...yy);
    const L=61,T=28,W=402,H=258, spanX=Math.max(1,xhi-xlo),spanY=Math.max(1,yhi-ylo);
    const pt=k=>[L+(xy[k][0]-xlo)/spanX*W,T+H-(xy[k][1]-ylo)/spanY*H];
    const palette={1:'#BA3D35',2:'#1667AD'};
    let svg=`<rect x="0" y="0" width="520" height="350" fill="#FCFDFE" rx="8"/>`;
    // Grids and axis scale are meaningful for the input coordinate values.
    const NX=Math.min(10,Math.ceil(spanX)),NY=Math.min(10,Math.ceil(spanY));
    for(let i=0;i<=NX;i++){
      const x=L+i*W/NX, val=xlo+(spanX*i/NX);
      svg+=`<path d="M${x.toFixed(1)},${T} V${T+H}" stroke="${i===0?'#6F8DA4':'#E2EAF1'}" stroke-width="${i===0?1.8:1}"/>`;
      svg+=`<text x="${x.toFixed(1)}" y="${T+H+18}" fill="#506C83" font-size="11" text-anchor="middle">${Number(val.toFixed(1))}</text>`;
    }
    for(let i=0;i<=NY;i++){
      const y=T+H-i*H/NY, val=ylo+(spanY*i/NY);
      svg+=`<path d="M${L},${y.toFixed(1)} H${L+W}" stroke="${i===0?'#6F8DA4':'#E2EAF1'}" stroke-width="${i===0?1.8:1}"/>`;
      svg+=`<text x="${L-14}" y="${(y+3.6).toFixed(1)}" fill="#506C83" font-size="11" text-anchor="middle">${Number(val.toFixed(1))}</text>`;
    }
    svg+=`<text x="${L+W+16}" y="${T+H+18}" font-size="11" fill="#3F617A">X</text>`;
    svg+=`<text x="${L-21}" y="${T-11}" font-size="11" fill="#3F617A">Y</text>`;
    if(routes.length){
      svg+='<defs><marker id="ex-v8-red" markerWidth="7" markerHeight="7" refX="5.2" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="#BA3D35"/></marker><marker id="ex-v8-blue" markerWidth="7" markerHeight="7" refX="5.2" refY="3" orient="auto"><path d="M0 0 L6 3 L0 6Z" fill="#1667AD"/></marker></defs>';
      for(const rt of routes){
        const points=[0,...rt.stops.map(st=>st.id),0].map(k=>pt(k));
        const color=palette[rt.truck]||palette[1],offset=rt.truck===1?-4:4;
        for(let j=1;j<points.length;j++){
          const from=points[j-1],to=points[j],s=[from[0]+offset,from[1]+offset],e=[to[0]+offset,to[1]+offset];
          const elbow=rt.truck===1?[e[0],s[1]]:[s[0],e[1]];
          const distance=Math.hypot(e[0]-elbow[0],e[1]-elbow[1]);
          const trim=distance>15?[e[0]-(e[0]-elbow[0])*13/distance,e[1]-(e[1]-elbow[1])*13/distance]:e;
          const d=`M${s[0].toFixed(1)},${s[1].toFixed(1)} L${elbow[0].toFixed(1)},${elbow[1].toFixed(1)} L${trim[0].toFixed(1)},${trim[1].toFixed(1)}`;
          svg+=`<path d="${d}" stroke="${color}" stroke-width="3" stroke-linejoin="round" stroke-linecap="round" fill="none" marker-end="url(#ex-v8-${rt.truck===1?'red':'blue'})" ${rt.truck===2?'stroke-dasharray="7 5"':''}/>`;
        }
      }
    }
    // Site labels communicate the data, not just an anonymous numbered node.
    xy.forEach((pos,i)=>{
      const [x,y]=pt(i);
      if(!i){
        svg+=`<rect x="${x-26}" y="${y-16}" rx="7" width="52" height="32" fill="#184C6B" stroke="#103B59" stroke-width="1.5"/>`;
        svg+=`<text x="${x}" y="${y+4.5}" fill="white" font-size="13" font-weight="700" text-anchor="middle">拠点</text>`;
        
      }else{
        svg+=`<circle cx="${x}" cy="${y}" r="17.5" fill="white" stroke="#174F72" stroke-width="2.8"/>`;
        svg+=`<text x="${x}" y="${y+5}" fill="#164C70" font-size="15" text-anchor="middle" font-weight="700">${i}</text>`;
        const labelW=102, lx=x>365?x-labelW-22:x+22, ly=y<65?y+9:y-28;
        const label=`${siteData[i-1].demand}箱`;
        svg+=`<rect x="${lx.toFixed(1)}" y="${ly.toFixed(1)}" width="${labelW}" height="23" rx="5" fill="#EDF5FB" stroke="#A9C0D0"/>`;
        svg+=`<text x="${(lx+labelW/2).toFixed(1)}" y="${(ly+16).toFixed(1)}" fill="#1A506E" font-size="12" font-weight="700" text-anchor="middle">避難所${i}・${label}</text>`;
      }
    });
    $(id).setAttribute('viewBox','0 0 520 350');
    $(id).innerHTML=svg;
  }
  function shelters() {
    return state ? state.shelters : (excelData?.demand ?? presets.demand).map((d,i) => ({id:i+1,name:`避難所${i+1}`,demand:d,received:0,gamma:excelData?.gamma?.[i] ?? 1}));
  }
  function renderExcelSummary() {
    const data=excelData||defaultExcelData;
    const facts=[['拠点在庫',`${data.stock}箱`],['避難所',`${data.demand.length}か所`],
      ['車両','2台'],['配送可能回数',`${data.rounds}回`]];
    $('ex-dataset-overview').innerHTML=facts.map(([label,val])=>
      `<div class="ex-dataset-fact"><small>${escapeHTML(label)}</small><strong>${escapeHTML(val)}</strong></div>`).join('');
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
    $('ex-sigma-stop').value=state ? (state.sigmaStop ?? 5) : (excelData?.sigmaStop ?? 5);
    $('ex-shelters').innerHTML = rows.map(r => `<tr><td>${escapeHTML(r.name)}</td><td><input id="ex-d-${r.id}" type="number" min="1" max="1000" step="1" value="${r.demand}" aria-label="${escapeHTML(r.name)}の必要量"></td><td>${r.received}</td><td><input class="ex-urgency" id="ex-g-${r.id}" type="number" inputmode="decimal" min="0.001" max="100" step="any" value="${Number(r.gamma ?? 1)}" aria-label="${escapeHTML(r.name)}の緊急度"></td></tr>`).join('');
    for (const id of ['ex-stock','ex-capacity','ex-capacity2','ex-rounds','ex-min-visit','ex-sigma-stop']) $(''+id).disabled = !!state || busy;
    $('ex-state-label').textContent = `第${state ? state.round : 1}回配送前｜拠点在庫 ${$('ex-stock').value}箱`;
    renderExcelSummary();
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
      mode:'six', previousJob, stock:readNumber('ex-stock'),
      capacity:readNumber('ex-capacity'), capacity2:readNumber('ex-capacity2'), rounds:readNumber('ex-rounds'),
      target:readNumber('ex-target')/100,
      demand:rows.map(r => readNumber(`ex-d-${r.id}`)),
      gamma:rows.map(r => readNumber(`ex-g-${r.id}`)),
      minVisit:readNumber('ex-min-visit'), sigmaStop:readNumber('ex-sigma-stop'), delta:readNumber('ex-delta'), keep:true, compute:'auto',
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
  function chooseByPriority(mode=$('ex-priority').value) {
    const front=result?.front||[];
    if (!front.length) return null;
    const fastest=Math.min(...front.map(p=>p.f2));
    if (mode==='time')return [...front].sort((a,b)=>a.f2-b.f2||a.f3-b.f3)[0].id;
    if (mode==='urgency')return [...front].sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0].id;
    return front.filter(p=>p.f2<=fastest+15+1e-8).sort((a,b)=>a.f3-b.f3||a.f2-b.f2)[0].id;
  }
  // The selector does not change Δ or regenerate the Pareto candidates.
  // It only determines which already-computed plan is initially selected.
  function updatePriorityDetail() {
    // The choice only selects one of the existing efficient plans; γ and Δ
    // remain user-provided constants and the optimizer is not re-run.
    const mode=$('ex-priority').value;
    reflectPriorityCards('ex-priority');
    $('ex-run').textContent=result&&!confirmed?'選択した基準の結果を見る':'配分・輸送計画を計算';
    const example=$('ex-priority-result');
    if(result?.front?.length){
      const id=chooseByPriority(), candidate=result.front.find(p=>p.id===id);
      if(candidate){
        const eligible=result.front.filter(p=>p.f2<=Math.min(...result.front.map(x=>x.f2))+15+1e-8);
        const note=($('ex-priority').value==='balance' && eligible.length===1 && result.front.length>1)
          ? '（15分以内の候補が1案のみのため、配送時間優先と同じ計画です）' : '';
        example.textContent=`現在の設定で選ばれる計画：案${candidate.id}（合計所要時間 約${number(candidate.f2)}分・途中不足度 ${number(candidate.f3,3)}）${note}`;
        example.hidden=false;
      }else{example.textContent='';example.hidden=true;}
    }else{example.textContent='';example.hidden=true;}
  }
  let activeHelp = null;
  function closeHelp() {
    if(activeHelp)activeHelp.setAttribute('aria-expanded','false');
    activeHelp=null;
    $('ex-help-popover').hidden=true;
  }
  function positionHelp() {
    if(!activeHelp)return;
    const rect=activeHelp.getBoundingClientRect();
    if(rect.bottom<0 || rect.top>window.innerHeight){closeHelp();return;}
    const popup=$('ex-help-popover');
    const w=popup.offsetWidth,h=popup.offsetHeight;
    popup.style.left=`${Math.max(12,Math.min(rect.left,window.innerWidth-w-12))}px`;
    const below=rect.bottom+9,above=rect.top-h-9;
    popup.style.top=`${(below+h<=window.innerHeight-12||above<12)?below:above}px`;
  }
  function toggleHelp(button) {
    if(activeHelp===button){closeHelp();return;}
    closeHelp();
    const popup=$('ex-help-popover');
    popup.textContent=button.dataset.exTooltip;
    popup.hidden=false;
    button.setAttribute('aria-expanded','true');
    activeHelp=button;
    positionHelp();
  }
  root.addEventListener('click',event=>{
    const help=event.target.closest?.('[data-ex-tooltip]');
    if(help){event.preventDefault();event.stopPropagation();toggleHelp(help);}
    else if(activeHelp)closeHelp();
  });
  document.addEventListener('click',()=>{if(activeHelp)closeHelp();});
  document.addEventListener('keydown',event=>{if(event.key==='Escape')closeHelp();});
  window.addEventListener('resize',closeHelp);
  window.addEventListener('scroll',positionHelp,true);
  const PRIORITY_LABELS = {time:'配送時間優先',urgency:'早期供給優先',balance:'時間・早期供給の両立'};
  function priorityLabel(key) {return PRIORITY_LABELS[key] || '未設定';}
  function reflectPriorityCards(id) {
    const input=$(id),group=input.closest('[data-ex-priority-group]');
    if (!group) return;
    group.querySelectorAll('[data-ex-priority-choice]').forEach(button=>{
      const active=button.dataset.exPriorityChoice===input.value;
      button.setAttribute('aria-pressed',String(active));
      button.closest('[data-ex-priority-value]').classList.toggle('is-selected',active);
    });
  }
  function syncNextPriorityCards() {
    reflectPriorityCards('ex-next-priority');
  }
  function recommendReason() {
    const candidateId = chooseByPriority();
    if (candidateId == null) return '該当する配送計画がありません。';
    const m=$('ex-priority').value;
    if (m==='time') return `案${candidateId}は、所要時間が最も短いため推奨しています。`;
    if (m==='urgency') return `案${candidateId}は、途中不足度が最も小さいため推奨しています。`;
    return `案${candidateId}は、最短時間＋15分以内で途中不足度が最も小さいため推奨しています。`;
  }
  function plan() {return result?.front.find(p => p.id === selected) || null;}
  function firstRoundStops(p) {return p.routes.filter(r => r.round === result.round).flatMap(r => r.stops);}

  async function run() {
    if (busy) return;
    try {
      const data = payload();
      result = null; confirmed = false;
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
      manualChoice=false;selected = chooseByPriority() ?? (result.front[0]?.id);
      if (selected == null) throw Error('条件を満たす配送計画がありません。');
      renderResults(); updatePriorityDetail(); setStatus('配送計画を作成しました。'); show(1);
    } catch (err) {setStatus(err.message,true);show(0);}
    finally {setBusy(false);}
  }

function explainCandidateSelection(){
  const front=result?.front||[];
  if(front.length===1)return '比較可能な計画は1案のみです。優先基準を変えても配送時間・配送量・経路は同じです。';
  const chosen=['time','urgency','balance'].map(k=>chooseByPriority(k));
  if(new Set(chosen).size===1)return '現在の候補では、どの基準でも同じ案が選ばれます。';
  if($('ex-priority').value==='balance'&&chosen[0]===chosen[2])return '最短＋15分以内では時間優先と同じ案が選ばれます。';
  if(manualChoice)return '現在は手動選択中です。優先基準を選び直すと推奨案に戻ります。';
  return '同じ条件で、優先基準ごとに選ぶ案を比較しています。';
}
function renderExamplePriorityComparison(){
  const front=result?.front||[];const panel=$('ex-priority-comparison');panel.textContent='';
  if(!front.length)return;
  const labels={time:'① 配送時間優先',urgency:'② 早期供給優先',balance:'③ 時間・早期供給の両立'};
  for(const mode of ['time','urgency','balance']){
    const id=chooseByPriority(mode),p=front.find(q=>q.id===id);
    if(!p)continue;
    const item=document.createElement('div');item.className='ex-priority-comparison-item';
    if($('ex-priority').value===mode)item.classList.add('is-active');
    const label=document.createElement('span');label.textContent=labels[mode];
    const title=document.createElement('strong');title.textContent=`案${id}`;
    const detail=document.createElement('small');detail.textContent=`約${number(p.f2)}分 · 途中不足度 ${number(p.f3,3)} · ${p.total}箱`;
    item.append(label,title,detail);panel.append(item);
  }
  $('ex-candidate-guidance').textContent=explainCandidateSelection();
}
function refreshExampleRecommendation(){
  if(!result?.front?.length)return;
  const chosen=chooseByPriority();
  $('ex-choice').innerHTML=result.front.map(p=>`<option value="${p.id}">案${p.id}（${p.total}箱・約${number(p.f2)}分）${p.id===chosen?'｜推奨':''}</option>`).join('');
  $('ex-choice').value=String(selected);
  $('ex-recommend-help').dataset.exTooltip = recommendReason();
  renderExamplePriorityComparison();
}
function renderResults() {
  $('ex-route-round').innerHTML = Array.from({length:result.remainingRounds},(_,i)=>`<option value="${result.round+i}">第${result.round+i}回</option>`).join('');
  $('ex-truck').value = 'all';
  $('ex-choice-box').hidden = result.front.length <= 1;
  refreshExampleRecommendation();
  renderHistory();renderSelected();
}
  function renderSelected() {
    const p = plan(); if (!p) return;
    const recommendedId=chooseByPriority();
    $('ex-candidate-table').innerHTML=result.front.map(q=>`<tr class="${q.id===selected?'is-selected':''} ${q.id===recommendedId?'is-recommended':''}"><td>案${q.id}</td><td>${q.id===selected?(manualChoice?'手動選択'+(q.id===recommendedId?'・推奨':''):priorityLabel($('ex-priority').value)+'・推奨'):(q.id===recommendedId?'推奨':'―')}</td><td>${q.total}箱</td><td>約${number(q.f2)}分</td><td>${number(q.f3,3)}</td><td><button type="button" data-select-plan="${q.id}" aria-label="案${q.id}を選択">${q.id===selected?'選択中':'選択'}</button></td></tr>`).join('');
    $('ex-candidate-table').querySelectorAll('[data-select-plan]').forEach(btn=>btn.addEventListener('click',()=>{selected=Number(btn.dataset.selectPlan);manualChoice=true;renderSelected();}));
    refreshExampleRecommendation();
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
    $('ex-history-jump').hidden = !list.length;
    $('ex-history-body').innerHTML = list.map(entry=>`<tr><td><button type="button" class="ex-history-select" data-history-round="${Number(entry.round)}" aria-expanded="${historyFocus===entry.round}">第${Number(entry.round)}回を表示</button></td><td>${escapeHTML(priorityLabel(entry.priority))}</td><td>${Number(entry.actual)}箱</td><td>${Number(entry.replenishment)}箱</td><td>${Number(entry.stock)}箱</td><td>${Number(entry.stockAfterReplenishment??entry.stock)}箱</td><td>${number(entry.minutes)}分</td></tr>`).join('');
    $('ex-history-body').querySelectorAll('[data-history-round]').forEach(btn=>btn.addEventListener('click',()=>{
      const round=Number(btn.dataset.historyRound);
      historyFocus=historyFocus===round?null:round;
      renderHistory();
      if(historyFocus)$('ex-history-detail').scrollIntoView({block:'nearest',behavior:'auto'});
    }));
    const focus=list.find(item=>item.round===historyFocus);
    $('ex-history-detail').hidden=!focus;
    if(!focus)return;
    $('ex-history-detail-title').textContent=`第${focus.round}回の配送計画｜${priorityLabel(focus.priority)}`;
    metrics('ex-history-metrics',[
      ['配送量',`${focus.actual}箱`],['所要時間',`約${number(focus.minutes)}分`],
      ['配送後の在庫',`${focus.stock}箱`],['配分評価許容幅',`Δ=${number(focus.delta??0,3)}`],
    ]);
    const shelterRows=focus.sheltersBefore||[];
    const delivered=focus.deliveredByShelter||[];
    $('ex-history-shelters').innerHTML=shelterRows.length ? shelterRows.map((r,i)=>`<tr><td>${escapeHTML(r.name)}</td><td>${r.demand}箱</td><td>${delivered[i]||0}箱</td><td>${r.received+(delivered[i]||0)}箱</td></tr>`).join('') : '<tr><td colspan="4">当時の詳細は保存されていません。</td></tr>';
    const routes=focus.routes||[];
    $('ex-history-routes').innerHTML=routes.length ? routes.map(rt=>`<div class="ex-vehicle-card"><div class="ex-vehicle-head"><i class="ex-color-dot ex-dot-${rt.truck}"></i><strong>車両${rt.truck}</strong><span>${rt.total}箱</span><span>約${number(rt.minutes)}分</span></div><div class="ex-vehicle-stops">拠点 → ${rt.stops.map(st=>`<b>${escapeHTML(st.name)}（${st.qty}箱）</b>`).join(' → ')} → 拠点</div></div>`).join('') : '<div class="ex-vehicle-card">配送経路の記録はありません。</div>';
    if(shelterRows.length)drawMap('ex-history-map',routes,shelterRows);
    else $('ex-history-map').innerHTML='';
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
        priority:$('ex-priority').value,manualSelection:manualChoice,reason:'例題：選択計画の第1回を反映'};
      setBusy(true); setStatus(`第${r.round}回配送後の状態を計算しています…`);
      const nextState = await api('/api/transport-example/advance',data);
      state = nextState; previousJob = job; confirmed = true;
      $('ex-state-label').textContent = state.rounds>0 ?
        `第${state.round}回配送前｜拠点在庫 ${state.hubs[0].stock}箱` :
        `第${state.round-1}回配送終了｜拠点在庫 ${state.hubs[0].stock}箱`;
      renderHistory();
      const last = state.history.at(-1);
      $('ex-simulation-note').textContent = `第${last.round}回の計画配送量を反映しました。`;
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
      $('ex-replenishment').value = '10';
      $('ex-extra-rounds').value = '2';
      $('ex-next-priority').value=$('ex-priority').value;
      syncNextPriorityCards();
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
      const nextPriority=$('ex-next-priority').value;
      const payload={jobId:previousJob,replenishment:readNumber('ex-replenishment')};
      if(state.rounds===0) payload.extraRounds=readNumber('ex-extra-rounds');
      setBusy(true);
      const updated=await api('/api/transport-example/replenish',payload);
      state=updated;
      renderHistory();
      result=null;selected=null;confirmed=false;
      renderInputs();
      $('ex-priority').value=nextPriority;
      updatePriorityDetail();
      show(0);
      setStatus(`次回は「${priorityLabel(nextPriority)}」の条件で再計算します。`);
    } catch (err) { setStatus(err.message,true); }
    finally {setBusy(false);}
    if (!confirmed && state && !result) await run();
  }
  function reset() {
    if (busy) return;
    state=null;result=null;job=null;previousJob=null;selected=null;confirmed=false;excelData=defaultExcelData;historyFocus=null;manualChoice=false;
    $('ex-priority').value='time';$('ex-next-priority').value='time';syncNextPriorityCards();
    $('ex-excel-file').value='';$('ex-excel-status').textContent='Excel標準データを読込済';
    $('ex-excel-change-panel').hidden=true; $('ex-excel-change').setAttribute('aria-expanded','false');
    renderInputs();updatePriorityDetail();closeHelp();show(0);setStatus();
  }
  root.querySelectorAll('[data-step],[data-go]').forEach(button => button.addEventListener('click', () => {
    if (busy) return;
    const target = Number(button.dataset.step ?? button.dataset.go);
    if (confirmed && target < 3) return;
    if (target === 3 && !confirmed) {simulateDelivery();return;}
    show(target);
    if (target === 2) renderRoutes();
  }));
  $('ex-excel-change').addEventListener('click',()=>{
    if(busy||state)return;
    const panel=$('ex-excel-change-panel'); panel.hidden=!panel.hidden;
    $('ex-excel-change').setAttribute('aria-expanded',String(!panel.hidden));
  });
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
      renderInputs();updatePriorityDetail();
      $('ex-excel-status').textContent=`変更したExcelを読込済｜避難所${excelData.demand.length}か所`;
      $('ex-excel-change-panel').hidden=true; $('ex-excel-change').setAttribute('aria-expanded','false');
      setStatus('変更したExcelの設定を反映しました。');show(0);
    }catch(err){setStatus(err.message,true);}
    finally{setBusy(false);}
  });
  // Both the first plan and the next-round plan use the same three choices.
  root.querySelectorAll('[data-ex-priority-choice]').forEach(button=>button.addEventListener('click',()=>{
    const group=button.closest('[data-ex-priority-group]');
    const input=$(group.dataset.exPriorityGroup),next=button.dataset.exPriorityChoice;
    if(!Object.prototype.hasOwnProperty.call(PRIORITY_LABELS,next)||input.value===next)return;
    input.value=next;
    input.dispatchEvent(new Event('change',{bubbles:true}));
  }));
  $('ex-priority').addEventListener('change',()=>{
    if(result&&!confirmed){manualChoice=false;selected=chooseByPriority();renderResults();}
    updatePriorityDetail();
  });
  $('ex-reset').addEventListener('click',reset);
  $('ex-run').addEventListener('click',()=>{if(result&&!confirmed){show(1);return;}run();});
  $('ex-choice').addEventListener('change',()=>{
    selected = Number($('ex-choice').value);
    manualChoice=true;renderSelected();
  });
  $('ex-route-round').addEventListener('change',renderRoutes);
  $('ex-truck').addEventListener('change',renderRoutes);
  $('ex-replan').addEventListener('click',replenishAndReplan);
  $('ex-next-priority').addEventListener('change',syncNextPriorityCards);
  $('ex-history-jump').addEventListener('click',()=>{
    $('ex-history').scrollIntoView({behavior:'smooth',block:'start'});
  });
  root.querySelector('[data-panel="0"]').addEventListener('input',event=>{
    if(event.target?.id==='ex-priority')return;
    if (result && !confirmed && !busy) {
      result=null;selected=null;updatePriorityDetail();
      show(0);setStatus('条件が変わりました。もう一度計算してください。');
    }
  });
  reset();
})();
