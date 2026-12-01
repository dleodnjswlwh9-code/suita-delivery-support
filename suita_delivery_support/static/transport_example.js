(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const root = $('transport-example');
  if (!root) return;
  const escapeHTML = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number = (v, places = 1) => Number(v).toFixed(places).replace(/\.0+$/, '');
  const presets = {demand:[20,10,10,10],xy:[[1,2],[4,1],[2,5],[5,4]],stock:18,capacity:6};
  let state = null, result = null, job = null, previousJob = null, selected = null;
  let busy = false, confirmed = false, step = 0;
  const helpPopover = $('ex-help-popover');
  let openHelpButton = null;
  function closeHelp() {
    if (!openHelpButton) return;
    openHelpButton.setAttribute('aria-expanded', 'false');
    helpPopover.hidden = true;
    openHelpButton = null;
  }
  function positionHelp() {
    if (!openHelpButton) return;
    const rect = openHelpButton.getBoundingClientRect();
    const width = window.innerWidth, height = window.innerHeight, pad = 12, gap = 8;
    helpPopover.style.maxWidth = `${Math.max(170,width-2*pad)}px`;
    const w = helpPopover.offsetWidth, h = helpPopover.offsetHeight;
    const x = Math.max(pad, Math.min(rect.left, width-w-pad));
    const y = rect.bottom+gap+h <= height-pad ? rect.bottom+gap : Math.max(pad,rect.top-h-gap);
    helpPopover.style.left = `${Math.round(x)}px`;
    helpPopover.style.top = `${Math.round(y)}px`;
  }
  root.addEventListener('click', event => {
    const btn = event.target.closest?.('.ex-help');
    if (!btn) { closeHelp(); return; }
    event.preventDefault(); event.stopPropagation();
    if (openHelpButton === btn) { closeHelp(); return; }
    closeHelp();
    helpPopover.textContent = btn.dataset.help || '';
    if (!helpPopover.textContent) return;
    helpPopover.hidden = false;
    openHelpButton = btn;
    btn.setAttribute('aria-expanded','true');
    positionHelp();
  });
  document.addEventListener('click', event => {
    if (!event.target.closest?.('#transport-example .ex-help')) closeHelp();
  });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && openHelpButton) {closeHelp();}
  });
  window.addEventListener('resize', positionHelp);
  window.addEventListener('scroll', positionHelp, {passive:true, capture:true});

  function setStatus(message = '', error = false) {
    $('ex-status').textContent = message;
    $('ex-status').className = error ? 'error' : '';
  }
  function show(n) {
    if (n > 0 && !result) return;
    if (confirmed && n < 3) return;
    step = n;
    closeHelp();
    root.querySelectorAll('[data-panel]').forEach(el => {el.hidden = Number(el.dataset.panel) !== n;});
    root.querySelectorAll('[data-step]').forEach(el => {
      el.disabled = busy || (Number(el.dataset.step) > 0 && !result) || (confirmed && Number(el.dataset.step) < 3);
      el.classList.toggle('is-current', Number(el.dataset.step) === n);
      if (Number(el.dataset.step) === n) el.setAttribute('aria-current', 'step');
      else el.removeAttribute('aria-current');
    });
  }
  function metrics(id, entries) {
    $(id).innerHTML = entries.map(([label, value, help]) => `<div><small>${escapeHTML(label)}${help ? ` <button type="button" class="ex-help" data-help="${escapeHTML(help)}" aria-label="${escapeHTML(label)}の説明を表示" aria-expanded="false" aria-controls="ex-help-popover">?</button>` : ''}</small><b>${escapeHTML(value)}</b></div>`).join('');
  }
  function drawMap(id, routes = []) {
    const coords = [[0,0], ...presets.xy];
    const pt = ([x,y]) => [42+x*44,260-y*32];
    const colors = {1:'#c94740',2:'#176dc0'};
    let svg = '';
    for (let i=0;i<=7;i++) {
      const [x,y] = pt([i,i]);
      svg += `<path d="M${x} 24 V260 M42 ${y} H350" stroke="#e1e9f3" stroke-width="1"/>`;
    }
    routes.forEach(route => {
      const nodes = [0,...route.stops.map(s => s.id),0].map(idx => pt(coords[idx]));
      const points = nodes.flatMap((node,i) => i ? [`${node[0]},${nodes[i-1][1]}`,node.join(',')] : [node.join(',')]).join(' ');
      svg += `<polyline points="${points}" fill="none" stroke="${colors[route.truck]}" stroke-width="4" stroke-linejoin="round" opacity=".88" ${route.truck === 2 ? 'stroke-dasharray="9 4"' : ''}/>`;
    });
    coords.forEach((coord,i) => {
      const [x,y] = pt(coord);
      svg += `<circle cx="${x}" cy="${y}" r="14" fill="${i?'#fff':'#1e4f7d'}" stroke="#1e4f7d" stroke-width="2"/><text x="${x}" y="${y+5}" fill="${i?'#1e4f7d':'#fff'}" font-size="13" text-anchor="middle" font-weight="bold">${i||'拠'}</text>`;
    });
    svg += `<text x="42" y="286" font-size="13" fill="#52677b">拠：拠点　1〜4：避難所（模式図）</text>`;
    $(id).innerHTML = svg;
  }
  function shelters() {
    return state ? state.shelters : presets.demand.map((d,i) => ({id:i+1,name:`避難所${i+1}`,demand:d,received:0}));
  }
  function renderInputs() {
    const rows = shelters();
    $('ex-stock').value = state ? state.hubs[0].stock : presets.stock;
    $('ex-capacity').value = state ? state.hubs[0].vehicles[0].capacity : presets.capacity;
    $('ex-rounds').value = state ? state.rounds : 2;
    $('ex-target').value = state ? Math.round(state.target*100) : 50;
    $('ex-shelters').innerHTML = rows.map(r => `<tr><td>${escapeHTML(r.name)}</td><td><input id="ex-d-${r.id}" type="number" min="1" max="1000" step="1" value="${r.demand}" aria-label="${escapeHTML(r.name)}の必要量"></td><td>${r.received}</td><td><input class="ex-urgency" id="ex-g-${r.id}" type="number" inputmode="decimal" min="0.001" max="100" step="any" value="${Number(r.gamma ?? 1)}" aria-label="${escapeHTML(r.name)}の緊急度"></td></tr>`).join('');
    for (const id of ['ex-stock','ex-capacity','ex-rounds']) $(''+id).disabled = !!state || busy;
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
      capacity:readNumber('ex-capacity'), rounds:readNumber('ex-rounds'),
      target:readNumber('ex-target')/100,
      demand:rows.map(r => readNumber(`ex-d-${r.id}`)),
      gamma:rows.map(r => readNumber(`ex-g-${r.id}`)),
      minVisit:1, delta:0, keep:true, compute:'auto'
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
      selected = result.front.some(p => p.id === result.recommended) ? result.recommended : result.front[0]?.id;
      if (selected == null) throw Error('条件を満たす配送計画がありません。');
      renderResults(); setStatus('配送計画を作成しました。'); show(1);
    } catch (err) {setStatus(err.message,true);show(0);}
    finally {setBusy(false);}
  }
  function renderResults() {
    $('ex-route-round').innerHTML = Array.from({length:result.remainingRounds},(_,i)=>`<option value="${result.round+i}">第${result.round+i}回</option>`).join('');
    $('ex-truck').value = 'all';
    $('ex-choice-box').hidden = result.front.length <= 1;
    $('ex-choice').innerHTML = result.front.map(p => `<option value="${p.id}">案${p.id}（${p.total}箱・全配送回 約${number(p.f2)}分）${p.id === result.recommended?'｜推奨':''}</option>`).join('');
    $('ex-choice').value = String(selected);
    $('ex-next').hidden = true;
    $('ex-actual-controls').hidden = false;
    renderHistory();renderSelected();
  }
  function renderSelected() {
    const p = plan(); if (!p) return;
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
    if (!confirmed) {
      // A shelter may be visited by multiple vehicles; record one actual total per shelter.
      const quantities = new Map();
      current.forEach(stop => quantities.set(stop.id,(quantities.get(stop.id)||0)+stop.qty));
      $('ex-actual').innerHTML = r.shelters.filter(v=>quantities.has(v.id)).map(v=>{
        const qty=quantities.get(v.id);
        return `<tr><td>${escapeHTML(v.name)}</td><td>${qty}</td><td><input data-actual="${v.id}" type="number" min="0" max="${qty}" step="1" value="${qty}" aria-label="${escapeHTML(v.name)}に実際に届けた数"></td></tr>`;
      }).join('');
      $('ex-actual-plan').textContent = `第${r.round}回：計画配送量 ${firstTotal}箱 ／ 予定所要時間 約${number(p.roundTimes[0])}分`;
      $('ex-minutes').value = number(p.roundTimes[0]);
      $('ex-replenishment').value = '0';
      $('ex-actual-note').textContent = '';
    }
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
  async function confirmDelivery() {
    if (busy||confirmed||!plan()) return;
    try {
      const actual = {};
      root.querySelectorAll('[data-actual]').forEach(el => {
        if (!el.checkValidity() || el.value.trim() === '') throw Error('実際に届けた箱数を確認してください。');
        actual[el.dataset.actual] = Number(el.value);
      });
      const payload = {jobId:job,id:selected,actual,minutes:readNumber('ex-minutes')};
      setBusy(true);
      state = await api('/api/transport-example/advance',payload);
      previousJob = job;confirmed = true;
      $('ex-state-label').textContent = state.rounds>0 ?
        `第${state.round}回配送前｜拠点在庫 ${state.hubs[0].stock}箱` :
        `第${state.round-1}回配送終了｜拠点在庫 ${state.hubs[0].stock}箱`;
      $('ex-actual-controls').hidden = true;
      $('ex-next').hidden = false;
      renderHistory();
      const last = state.history.at(-1);
      $('ex-actual-note').textContent = `第${last.round}回の配送実績を登録しました。`;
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
        state.rounds>0 ? `残りの配送可能回数：${state.rounds}回。追加補給量を入力し、残りの避難所への配分を再計算できます。` :
        '既定の配送回数を終了しました。追加配送回数と補給量を設定して再計画できます。';
      setStatus('配送実績を反映しました。');
    } catch (err) {setStatus(err.message,true);}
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
      setStatus('追加補給と配送実績を反映しました。再配分を計算します。');
    } catch (err) { setStatus(err.message,true); }
    finally {setBusy(false);}
    if (!confirmed && state && !result) await run();
  }
  function reset() {
    if (busy) return;
    state=null;result=null;job=null;previousJob=null;selected=null;confirmed=false;
    renderInputs();show(0);setStatus();
  }
  root.querySelectorAll('[data-step],[data-go]').forEach(button => button.addEventListener('click', () => {
    const target = Number(button.dataset.step ?? button.dataset.go);
    if (confirmed && target < 3) return;
    show(target);
    if (target === 2) renderRoutes();
  }));
  $('ex-reset').addEventListener('click',reset);
  $('ex-run').addEventListener('click',run);
  $('ex-choice').addEventListener('change',()=>{
    selected = Number($('ex-choice').value);
    renderSelected();
  });
  $('ex-route-round').addEventListener('change',renderRoutes);
  $('ex-truck').addEventListener('change',renderRoutes);
  $('ex-confirm').addEventListener('click',confirmDelivery);
  $('ex-replan').addEventListener('click',replenishAndReplan);
  root.querySelector('[data-panel="0"]').addEventListener('input',()=>{
    if (result && !confirmed && !busy) {
      result=null;selected=null;
      show(0);setStatus('条件が変わりました。もう一度計算してください。');
    }
  });
  reset();
})();
