(()=>{
  'use strict';
  const labels={time:'配送時間を優先',urgency:'早期供給を優先',balance:'時間と早期供給の両立',fairness:'配分公平性を優先'};
  const descriptions={
    time:'生成した候補のうち、配送完了までの合計時間が最短の計画を選択します。',
    urgency:'設定した避難所別緊急度を使い、配送途中の不足が最小の計画を選択します。',
    balance:'最短時間から15分以内の候補のうち、途中不足が最小の計画を選択します。',
    fairness:'生成した候補のうち、最終的な配分の評価値が最小の計画を選択します。'
  };
  const read=()=>Object.hasOwn(labels,sessionStorage.getItem('cityPlanPriority'))?sessionStorage.getItem('cityPlanPriority'):'time';
  function set(value){
    if(!Object.hasOwn(labels,value))return;
    sessionStorage.setItem('cityPlanPriority',value);
    document.querySelectorAll('[data-city-priority]').forEach(x=>{if(x.value!==value)x.value=value;});
    document.querySelectorAll('[data-city-priority-note]').forEach(x=>x.textContent=descriptions[value]+' 目標配分率・緊急度・許容幅は変更しません。');
    document.dispatchEvent(new CustomEvent('cityPriorityChanged',{detail:{priority:value}}));
  }
  window.CityPriority={get:read,set,labels,descriptions};
  document.querySelectorAll('[data-city-priority]').forEach(x=>x.addEventListener('change',()=>set(x.value)));
  set(read());
})();