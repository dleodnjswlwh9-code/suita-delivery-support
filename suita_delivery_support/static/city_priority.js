(()=>{
  'use strict';
  const labels={time:'配送時間を優先',urgency:'早期供給を優先',balance:'時間と早期供給の両立'};
  const descriptions={
    time:'配送完了時間（F2）が最小の候補を選択します。',
    urgency:'途中の緊急度付き不足と最終不足を合わせた指標（F3）が最小の候補を選択します。',
    balance:'配送時間と不足度を候補内で0～1に正規化し、等重みの和が最小の候補を選択します。'
  };
  // Old sessions may contain the former fourth option. It is not a delivery priority.
  const read=()=>Object.hasOwn(labels,sessionStorage.getItem('cityPlanPriorityV54'))?sessionStorage.getItem('cityPlanPriorityV54'):'urgency';
  function set(value){
    if(!Object.hasOwn(labels,value))return;
    sessionStorage.setItem('cityPlanPriorityV54',value);
    document.querySelectorAll('[data-city-priority]').forEach(x=>{if(x.value!==value)x.value=value;});
    document.querySelectorAll('[data-city-priority-choice]').forEach(x=>{
      const active=x.dataset.cityPriorityChoice===value;
      x.setAttribute('aria-pressed',String(active));
      x.closest('[data-city-priority-value]')?.classList.toggle('is-selected',active);
    });
    document.querySelectorAll('[data-city-priority-note]').forEach(x=>x.textContent=descriptions[value]+' 目標配分率・緊急度・許容幅は変更しません。');
    document.dispatchEvent(new CustomEvent('cityPriorityChanged',{detail:{priority:value}}));
  }
  window.CityPriority={get:read,set,labels,descriptions};
  document.querySelectorAll('[data-city-priority]').forEach(x=>x.addEventListener('change',()=>set(x.value)));
  document.querySelectorAll('[data-city-priority-choice]').forEach(x=>x.addEventListener('click',()=>set(x.dataset.cityPriorityChoice)));
  set(read());
})();
