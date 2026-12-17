(()=>{
  'use strict';
  const flow=['home','examples','data','allocation','p0','routes','replenishment','results'];
  const page=document.body.dataset.activePage||'home', pos=flow.indexOf(page);
  let previous=Number(sessionStorage.getItem('suitaProgressMax')??'0');
  if(sessionStorage.getItem('suitaFlowVersion')!=='24'){previous=previous>=5?previous-1:previous;sessionStorage.setItem('suitaFlowVersion','24');sessionStorage.setItem('suitaProgressMax',String(previous));}
  if(pos<0)return;
  if(pos>previous+1 && !(page==='results' && previous>=flow.indexOf('routes'))){
    location.replace(flow[Math.min(previous+1,flow.length-1)]==='examples'?'/model-validation':
      ({home:'/',data:'/data',allocation:'/allocation',p0:'/p0',routes:'/routes',replenishment:'/replenishment',results:'/results'}[flow[Math.min(previous+1,flow.length-1)]]||'/'));
    return;
  }
  sessionStorage.setItem('suitaProgressMax',String(Math.max(previous,pos)));
  const routeFor={home:'/',examples:'/model-validation',data:'/data',allocation:'/allocation',p0:'/p0',routes:'/routes',replenishment:'/replenishment',results:'/results'};
  function target(a){try{const u=new URL(a.href,location.href);if(u.origin!==location.origin)return -1;return flow.findIndex(x=>routeFor[x]===u.pathname)}catch{return -1}}
  document.querySelectorAll('a[href]').forEach(a=>{
    const destination=target(a);if(destination<0)return;
    // All older pages can be revisited. Jumping over unvisited stages from a page is blocked.
    const allowed=destination<=pos+1 || (page==='routes'&&destination===flow.indexOf('results'));
    if(!allowed){a.setAttribute('aria-disabled','true');a.setAttribute('title','順番に前の画面から進んでください');a.classList.add('city-locked-link');
      a.addEventListener('click',e=>{e.preventDefault();e.stopImmediatePropagation();},true);}
  });
})();