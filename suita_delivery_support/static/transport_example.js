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
    $('ex-priority').value = state && state.shelters[1].gamma > state.shelters[0].gamma ? 'shelter2' : 'uniform';
    $('ex-shelters').innerHTML = rows.map(r => `<tr><td>${escapeHTML(r.name)}</td><td><input id="ex-d-${r.id}" type="number" min="1" max="1000" step="1" value="${r.demand}" aria-label="${escapeHTML(r.name)}の必要量"></td><td>${r.received}</td></tr>`).join('');
    for (const id of ['ex-stock','ex-capacity','ex-rounds']) $(''+id).disabled = !!state || busy;
    $('ex-state-label').textContent = `第${state ? state.round : 1}回の出発前｜拠点の在庫 ${$('ex-stock').value}箱`;
    drawMap('ex-input-map');
  }
  function readNumber(id) {
    const input = $(id);
    if (!input.checkValidity() || !input.value.trim()) throw Error(`${input.closest('label')?.textContent.trim() || '避難所の必要量'}を確認してください。`);
    return Number(input.value);
  }
  function payload() {
    const priority = $('ex-priority').value;
    const rows = shelters();
    return {
      mode:'four', previousJob, stock:readNumber('ex-stock'),
      capacity:readNumber('ex-capacity'), rounds:readNumber('ex-rounds'),
      target:readNumber('ex-target')/100,
      demand:rows.map(r => readNumber(`ex-d-${r.id}`)),
      gamma:rows.map(r => priority==='shelter2' && r.id===2 ? 2 : 1),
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
      setBusy(true); setStatus('配送案を計算しています…');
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
      if (selected == null) throw Error('配送できる計画が見つかりませんでした。');
      renderResults(); setStatus('配送予定を計算しました。'); show(1);
    } catch (err) {setStatus(err.message,true);show(0);}
    finally {setBusy(false);}
  }
  function renderResults() {
    $('ex-route-round').innerHTML = Array.from({length:result.remainingRounds},(_,i)=>`<option value="${result.round+i}">第${result.round+i}回</option>`).join('');
    $('ex-truck').value = 'all';
    $('ex-choice-box').hidden = result.front.length <= 1;
    $('ex-choice').innerHTML = result.front.map(p => `<option value="${p.id}">案${p.id}（約${number(p.f2)}分・${p.total}箱）${p.id === result.recommended?'｜おすすめ':''}</option>`).join('');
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
      ['必要な物資',`${overallNeed}箱`], ['拠点から届ける量',`${p.total}箱`],
      ['今回届ける量',`${firstTotal}箱`], ['まだ不足する量',`${Math.max(0,overallNeed-overallDelivered)}箱`]
    ]);
    $('ex-alloc').innerHTML = r.shelters.map((s,i) => {
      const now = current.filter(stop => stop.id === s.id).reduce((sum,stop)=>sum+stop.qty,0);
      const total = p.finalAllocation[i];
      const percentage = 100*total/s.demand;
      return `<tr><td>${escapeHTML(s.name)}</td><td>${s.demand}箱</td><td>${now}箱</td><td>${p.allocation[i]}箱</td><td>${number(percentage)}%<div class="ex-progress" aria-hidden="true"><span style="width:${Math.min(100,Math.max(0,percentage))}%"></span></div></td></tr>`;
    }).join('');
    $('ex-alloc-note').textContent = '「今回届ける量」は次の配送1回分、「配送予定の合計」は残りの配送回を含めた追加配送量です。';
    metrics('ex-route-metrics',[
      ['今回届ける量',`${firstTotal}箱`],
      ['全配送回の合計',`${p.total}箱`],
      ['配送時間の合計（目安）',`約${number(p.f2)}分`]
    ]);
    const minTime = Math.min(...r.front.map(q=>q.f2));
    const bestEarly = Math.min(...r.front.map(q=>q.f3));
    $('ex-choice-note').textContent = p.f2 === minTime ? 'この案は配送時間が最も短い案です。' : p.f3 === bestEarly ? 'この案は物資を早めに届けることを重視した案です。' : '配送時間と物資を届ける順序が異なる案です。';
    renderRoutes();
    if (!confirmed) {
      $('ex-actual').innerHTML = current.map(s=>`<tr><td>${escapeHTML(s.name)}</td><td>${s.qty}</td><td><input data-actual="${s.id}" type="number" min="0" max="${s.qty}" step="1" value="${s.qty}" aria-label="${escapeHTML(s.name)}に実際に届けた数"></td></tr>`).join('');
      $('ex-minutes').value = number(p.roundTimes[0]);
      $('ex-replenishment').value = 0;
      $('ex-actual-note').textContent = `第${r.round}回に実際に届けた箱数を入力してください。`;
    }
  }
  function renderRoutes() {
    const p = plan(); if (!p) return;
    const round = Number($('ex-route-round').value),truck=$('ex-truck').value;
    const routes = p.routes.filter(route=>route.round === round && (truck==='all'||route.truck===Number(truck)));
    $('ex-routes').innerHTML = routes.length ? routes.map(route=>`<tr><td>車両${route.truck}</td><td>拠点 → ${route.stops.map(stop=>`${escapeHTML(stop.name)}（${stop.qty}箱）`).join(' → ')} → 拠点</td><td>${route.total}箱</td><td>約${number(route.minutes)}分</td></tr>`).join('') : '<tr><td colspan="4">この回は配送しません。</td></tr>';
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
      const payload = {jobId:job,id:selected,actual,replenishment:readNumber('ex-replenishment'),minutes:readNumber('ex-minutes')};
      setBusy(true);
      state = await api('/api/transport-example/advance',payload);
      previousJob = job;confirmed = true;
      $('ex-actual-controls').hidden = true;
      $('ex-next').hidden = false;
      renderHistory();
      const last = state.history.at(-1);
      $('ex-actual-note').textContent = `第${last.round}回の配送を反映しました。`;
      const remaining = state.shelters.some(s => s.demand-s.received >= state.minVisit);
      const canReplan = state.rounds>0 && state.hubs[0].stock>=state.minVisit && remaining;
      $('ex-next-note').textContent = canReplan ? `拠点に${state.hubs[0].stock}箱残っています。残り${state.rounds}回の配送を計算できます。` : `今回の例題は終了です。合計${state.history.reduce((sum,item)=>sum+item.actual,0)}箱を配送しました。`;
      $('ex-replan').hidden = !canReplan;
      setStatus('配送実績を反映しました。');
    } catch (err) {setStatus(err.message,true);}
    finally {setBusy(false);}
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
  $('ex-replan').addEventListener('click',()=>{
    result=null;confirmed=false;selected=null;
    renderInputs();show(0);setStatus('在庫と供給済量を更新しました。次回の配送を計算してください。');
  });
  root.querySelector('[data-panel="0"]').addEventListener('input',()=>{
    if (result && !confirmed && !busy) {
      result=null;selected=null;
      show(0);setStatus('条件が変わりました。もう一度計算してください。');
    }
  });
  reset();
})();
