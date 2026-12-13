/* Predefined 107 representatives; no search, no 150m proximity computation. */
(()=>{
'use strict';
let source=null;
const $=id=>document.getElementById(id);
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
window.renderSuita107Map=function(){
  if(typeof map==='undefined'||!map||!window.google?.maps||!source)return;
  if(typeof clearMarkers==='function')clearMarkers(shelterMarkers);
  for(const point of source.points){
    const marker=new google.maps.Marker({
      map,position:{lat:point.lat,lng:point.lng},
      title:`配送代表点 ${point.id}：${point.name}`,
      icon:{path:google.maps.SymbolPath.CIRCLE,scale:point.memberNames.length>1?7:5.7,
        fillColor:'#246ea9',fillOpacity:.97,strokeColor:'#fff',strokeWeight:1.6},
      zIndex:point.memberNames.length>1?250:140
    });
    marker.addListener('click',()=>{
      const members=point.memberNames.map(n=>`<li>${escape(n)}</li>`).join('');
      infoWindow.setContent(`<div class="map-popup suita107-popup"><strong>配送代表点 ${point.id}：${escape(point.name)}</strong><div>所属避難所 ${point.memberNames.length}か所 ｜ ${point.depot==='D1'?'北部':'南部'}拠点</div><ul>${members}</ul></div>`);
      infoWindow.open(map,marker);
    });
    shelterMarkers.push(marker);
  }
  if(typeof fitToLoadedData==='function')fitToLoadedData();
};
window.installSuita107Groups=async function(){
 const status=$('nearby-distance-message');
 try{
   const response=await fetch('/static/suita107_representatives.json',{cache:'no-store'});
   if(!response.ok)throw Error('107代表点データを読み込めません');
   const data=await response.json();
   if(data.count!==107||data.originalShelterCount!==123||!Array.isArray(data.points)||data.points.length!==107)throw Error('代表点数が一致しません');
   const originals=new Map(shelterData.map(x=>[x.name,x]));
   const seen=new Set(), groups=[];
   for(const p of data.points){
     if(!Array.isArray(p.memberNames)||!p.memberNames.length||!Number.isFinite(p.lat)||!Number.isFinite(p.lng))throw Error('代表点情報が不正です');
     const members=p.memberNames.map(name=>{
       if(seen.has(name))throw Error('同じ避難所が複数の代表点に属しています');
       seen.add(name);
       const found=originals.get(name);
       if(!found)throw Error('避難所の対応を確認できません：'+name);
       return found;
     });
     groups.push({name:`配送代表点 ${p.id}：${p.name}`,lat:p.lat,lng:p.lng,
       members,sourcePointId:p.id,
       representative:{representativeMethod:'suita107-provided',lat:p.lat,lng:p.lng}});
   }
   if(seen.size!==123||originals.size!==123||groups.length!==107)throw Error('123避難所と107代表点の対応が不完全です');
   source=data;
   nearbyGroups=groups;
   nearbyReady=true;
   sessionStorage.removeItem('nearbyStraightData');
   if(status)status.textContent='123避難所を107か所の配送代表点に整理';
   if(typeof updatePlanShelterCounts==='function')updatePlanShelterCounts();
   window.renderSuita107Map();
 }catch(err){
   source=null;nearbyReady=false;nearbyGroups=[];
   if(status)status.textContent='代表点の読込に失敗しました：'+(err.message||'不明なエラー');
   console.error('[107 representative points]',err);
 }
};
})();
