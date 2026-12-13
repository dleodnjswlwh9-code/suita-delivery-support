/* precomputed 107 delivery representatives (suita_107.zip). This replaces only
 * the 150m clustering step on the EXISTING 配送計画 page. All other workflow and
 * optimization inputs remain on the ver12 original-facility model. */
(()=>{
'use strict';
let source=null;
const markerById=new Map();
const $=id=>document.getElementById(id);
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function eligible(s){return Number(s?.stock?.retortRice)>0&&Number(s?.stock?.water500ml)>0;}
function list(){
 const container=$('nearby-group-list');if(!container||!source)return;
 const search=String($('suita107-search')?.value||'').trim().toLocaleLowerCase('ja-JP');
 const result=source.points.filter(p=>[p.name,String(p.id),...p.memberNames,...p.sourceMemberIds.map(String)].some(x=>x.toLocaleLowerCase('ja-JP').includes(search)));
 $('nearby-group-count').textContent=`${result.length} / 107`;
 if(!result.length){container.textContent='該当する代表点がありません';return;}
 const fragment=document.createDocumentFragment();
 for(const p of result){
   const btn=document.createElement('button');btn.type='button';
   btn.className='suita107-result';btn.dataset.pointId=p.id;
   btn.innerHTML=`<span class="suita107-result-number">${p.id}</span><span class="suita107-result-main"><strong>${escape(p.name)}</strong><small>${p.memberNames.length>1?`所属避難所 ${p.memberNames.length}か所`:'単独の避難所'} ・ ${p.depot==='D1'?'北部':'南部'}</small></span>`;
   btn.addEventListener('click',()=>window.focusSuita107Point(p.id));
   fragment.append(btn);
 }
 container.replaceChildren(fragment);
}
window.focusSuita107Point=function(id){
 if(!source)return;
 const p=source.points.find(x=>x.id===Number(id));if(!p)return;
 for(const btn of document.querySelectorAll('.suita107-result'))btn.classList.toggle('is-focused',Number(btn.dataset.pointId)===p.id);
 const marker=markerById.get(p.id);
 if(typeof map==='undefined'||!map||!marker){
   $('nearby-distance-message').textContent=`代表点${p.id}：${p.name}`;return;
 }
 map.panTo({lat:p.lat,lng:p.lng});map.setZoom(Math.max(map.getZoom()||13,15));
 window.google.maps.event.trigger(marker,'click');
};
window.renderSuita107Map=function(){
 if(typeof map==='undefined'||!map||!window.google?.maps||!source)return;
 if(typeof clearMarkers==='function')clearMarkers(shelterMarkers);
 markerById.clear();
 for(const p of source.points){
   const marker=new google.maps.Marker({map,position:{lat:p.lat,lng:p.lng},title:`配送代表点 ${p.id}：${p.name}`,
     icon:{path:google.maps.SymbolPath.CIRCLE,scale:p.memberNames.length>1?7:5.7,
           fillColor:'#246ea9',fillOpacity:.97,strokeColor:'#fff',strokeWeight:1.6},
     zIndex:p.memberNames.length>1?250:140});
   marker.addListener('click',()=>{
     const members=p.memberNames.map(n=>`<li>${escape(n)}</li>`).join('');
     infoWindow.setContent(`<div class="map-popup suita107-popup"><strong>代表点 ${p.id}：${escape(p.name)}</strong><div>所属避難所 ${p.memberNames.length}か所 ｜ ${p.depot==='D1'?'北部':'南部'}拠点</div><ul>${members}</ul><div>代表点の座標 ${p.lat.toFixed(5)}, ${p.lng.toFixed(5)}</div></div>`);
     infoWindow.open(map,marker);
   });
   shelterMarkers.push(marker);markerById.set(p.id,marker);
 }
 if(typeof fitToLoadedData==='function')fitToLoadedData();
};
window.installSuita107Groups=async function(){
 const status=$('nearby-distance-message');
 try{
   const response=await fetch('/static/suita107_representatives.json',{cache:'no-store'});
   if(!response.ok)throw new Error('107代表点データが読み込めません');
   const data=await response.json();
   if(data.count!==107||data.originalShelterCount!==123||!Array.isArray(data.points)||data.points.length!==107)
     throw new Error('107代表点の件数が一致しません');
   const originals=new Map(shelterData.map(x=>[x.name,x]));
   const seen=new Set();const active=[];
   for(const p of data.points){
     if(!Array.isArray(p.memberNames)||!p.memberNames.length||!Number.isFinite(p.lat)||!Number.isFinite(p.lng))
       throw new Error('代表点データが不正です');
     const all=p.memberNames.map(name=>{
       if(seen.has(name))throw new Error('同じ避難所が複数の代表点に属しています');
       seen.add(name);
       if(!originals.has(name))throw new Error('元の避難所と照合できません：'+name);
       return originals.get(name);
     });
     const members=all.filter(eligible);
     if(members.length){active.push({name:`配送代表点 ${p.id}：${p.name}`,lat:p.lat,lng:p.lng,
       members,sourcePointId:p.id,representative:{representativeMethod:'suita107-provided',lat:p.lat,lng:p.lng}});}
   }
   if(seen.size!==123||originals.size!==123)throw new Error('元の123避難所との対応を確認できません');
   const eligibleCount=shelterData.filter(eligible).length;
   const counted=active.reduce((sum,g)=>sum+g.members.length,0);
   if(counted!==eligibleCount)throw new Error('配送対象避難所との対応に欠落があります');
   source=data;
   nearbyGroups=active;
   nearbyReady=true;
   // This local setting is a precomputed assignment, never a 150m result.
   sessionStorage.removeItem('nearbyStraightData');
   if(status)status.textContent=`107代表点を確認済み ｜ 輸送対象 ${eligibleCount}か所 → ${active.length}配送地点`;
   if(typeof updatePlanShelterCounts==='function')updatePlanShelterCounts();
   list();
   if(typeof renderSuita107Map==='function')renderSuita107Map();
 }catch(err){
   nearbyReady=false;nearbyGroups=[];
   if(status)status.textContent='データを読み込めません：'+(err.message||'エラー');
   console.error('[107 representative points]',err);
 }
};
$('suita107-search')?.addEventListener('input',list);
})();
