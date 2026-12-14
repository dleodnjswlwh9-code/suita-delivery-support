/* ver21: 123 original shelters as hollow blue rings and 107 predefined
   delivery representatives as hollow red rings. No connecting lines. */
(()=>{
'use strict';
let source=null;
let connectorLines=[];
const $=id=>document.getElementById(id);
const escape=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const validPosition=s=>Number.isFinite(Number(s?.lat))&&Number.isFinite(Number(s?.lng));
const coords=s=>({lat:Number(s.lat),lng:Number(s.lng)});
function resetOverlays(){
  if(typeof infoWindow!=='undefined'&&infoWindow)infoWindow.close();
  connectorLines.forEach(line=>line.setMap(null));
  connectorLines=[];
  if(typeof clearMarkers==='function')clearMarkers(shelterMarkers);
}
window.suita107VisualStats=null;
window.renderSuita107Map=function(){
  if(typeof map==='undefined'||!map||!window.google?.maps||!source)return;
  resetOverlays();
  const originals=new Map(shelterData.map(s=>[s.name,s]));
  const memberToPoint=new Map();
  // The mapping is retained in data, but connector lines are intentionally
  // not drawn. Operators see two comparable sets of hollow circle markers.
  for(const p of source.points){
    for(const name of p.memberNames)memberToPoint.set(name,p);
  }
  // Red representative rings are wider, so coincident blue shelter rings
  // remain visible on top of the same geographic position.
  // All representatives use hollow red rings, including integrated groups.
  if($('v23-representatives')?.checked!==false) for(const p of source.points){
    const merged=p.memberNames.length>1;
    const marker=new google.maps.Marker({
      map,position:coords(p),
      title:`配送代表点 ${p.id}：${p.name}`,
      icon:{path:google.maps.SymbolPath.CIRCLE,scale:merged?9.4:8.6,
        fillColor:'#ffffff',fillOpacity:0,
        strokeColor:'#c62f3d',strokeWeight:2.4},
      zIndex:230
    });
    marker.addListener('click',()=>{
      const members=p.memberNames.map(n=>`<li>${escape(n)}</li>`).join('');
      infoWindow.setContent(`<div class="map-popup suita107-popup"><strong>配送代表点 ${p.id}：${escape(p.name)}</strong><div>所属避難所 ${p.memberNames.length}か所 ｜ ${p.depot==='D1'?'北部':'南部'}拠点</div><ul>${members}</ul></div>`);
      infoWindow.open(map,marker);
    });
    shelterMarkers.push(marker);
  }
  // All 123 source shelters are blue, including those sharing a red point.
  if($('v23-original')?.checked!==false) for(const shelter of shelterData){
    if(!validPosition(shelter))continue;
    const ref=memberToPoint.get(shelter.name);
    const marker=new google.maps.Marker({
      map,position:coords(shelter),title:`避難所：${shelter.name}`,
      icon:{path:google.maps.SymbolPath.CIRCLE,scale:4.6,
        fillColor:'#ffffff',fillOpacity:0,strokeColor:'#2374c5',strokeWeight:2.1},
      zIndex:300
    });
    marker.addListener('click',()=>{
      infoWindow.setContent(`<div class="map-popup suita107-popup"><strong>${escape(shelter.name)}</strong><div>収容可能人数：${escape(shelter.capacity??'—')}人</div><div>配送代表点：${ref?escape(ref.name):'—'}</div></div>`);
      infoWindow.open(map,marker);
    });
    shelterMarkers.push(marker);
  }
  window.suita107VisualStats={
    originals:shelterData.filter(validPosition).length,
    representatives:source.points.length,
    mergedGroups:source.points.filter(p=>p.memberNames.length>1).length,
    connectors:connectorLines.length
  };
  if(!window.suita107ToggleChanging&&typeof fitToLoadedData==='function')fitToLoadedData();
};
for(const id of ['v23-original','v23-representatives']){
  $(id)?.addEventListener('change',()=>{
    window.suita107ToggleChanging=true;
    try{window.renderSuita107Map();}finally{window.suita107ToggleChanging=false;}
  });
}
window.installSuita107Groups=async function(){
 const status=$('nearby-distance-message');
 try{
   const response=await fetch('/static/suita107_representatives.json',{cache:'no-store'});
   if(!response.ok)throw Error('107代表点データを読み込めません');
   const data=await response.json();
   if(data.count!==107||data.originalShelterCount!==123||!Array.isArray(data.points)||data.points.length!==107)throw Error('代表点数が一致しません');
   const originals=new Map(shelterData.map(x=>[x.name,x]));
   const seen=new Set(),groups=[];
   for(const p of data.points){
     if(!Array.isArray(p.memberNames)||!p.memberNames.length||!validPosition(p))throw Error('代表点情報が不正です');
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
   source=data;nearbyGroups=groups;nearbyReady=true;
   sessionStorage.removeItem('nearbyStraightData');
   if(status)status.textContent=''; // Summary counters remain above the map and in the legend
   if(typeof updatePlanShelterCounts==='function')updatePlanShelterCounts();
   window.renderSuita107Map();
 }catch(err){
   source=null;nearbyReady=false;nearbyGroups=[];resetOverlays();
   if(status)status.textContent='代表点の読込に失敗しました：'+(err.message||'不明なエラー');
   console.error('[107 representative points]',err);
 }
};
})();
