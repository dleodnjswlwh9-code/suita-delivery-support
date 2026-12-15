/* Viewport-safe help: hover/focus preview and click-to-toggle persistent tooltip. */
(()=>{
 'use strict';
 const sourceSelector='.condition-help, .p70-tip, .r32-help-button';
 let active=null, pop=null, pinned=false;
 const remove=()=>{if(pop){pop.remove();pop=null;}active=null;pinned=false;};
 const sourceText=el=>{
   const inner=el.matches('.p70-tip')?el.querySelector(':scope > span'):(el.matches('.r32-help-button')?document.getElementById(el.getAttribute('aria-describedby')):el.querySelector('.condition-tooltip')); 
   return inner?inner.textContent.replace(/\s+/g,' ').trim():'';
 };
 function position(){
   if(!active||!pop)return;
   const rect=active.getBoundingClientRect(),pad=12,gap=11;
   const available=Math.max(180,window.innerWidth-pad*2);
   pop.style.maxWidth=`${available}px`;
   pop.style.width='max-content';
   let w=pop.offsetWidth,h=pop.offsetHeight;
   // Use the side of the icon with the most horizontal room, keeping
   // the note entirely inside the viewport at browser zoom 100%.
   let x=rect.left;
   if(x+w>window.innerWidth-pad)x=rect.right-w;
   x=Math.max(pad,Math.min(x,window.innerWidth-w-pad));
   const below=window.innerHeight-rect.bottom-pad-gap;
   const above=rect.top-pad-gap;
   let y=below>=h?rect.bottom+gap:above>=h?rect.top-h-gap:null;
   if(y===null){
     // Near the viewport bottom/right, move to the left or right of the icon.
     const leftSpace=rect.left-pad-gap,rightSpace=window.innerWidth-rect.right-pad-gap;
     if(Math.max(leftSpace,rightSpace)>=w){x=rightSpace>=leftSpace?rect.right+gap:rect.left-gap-w;y=rect.top+(rect.height-h)/2;}
     else y=(below>=above?rect.bottom+gap:rect.top-h-gap);
   }
   y=Math.max(pad,Math.min(y,window.innerHeight-h-pad));
   pop.style.left=`${Math.round(x)}px`;pop.style.top=`${Math.round(y)}px`;
 }
 function show(el, stick=false){
   const tip=sourceText(el);if(!tip)return;
   if(active===el){if(stick)pinned=true;return;}
   remove();active=el;pinned=stick;el.dataset.v75TipLen=String(tip.length);
   pop=document.createElement('div');pop.className='v75-floating-tooltip';pop.setAttribute('role','tooltip');pop.textContent=tip;pop.title=tip;
   document.body.append(pop);position();
 }
 function ready(){
   document.body.classList.add('v75-tooltip-ready');
   // Shared handlers also cover dynamically created information labels.
   document.addEventListener('pointerover',e=>{
     const target=e.target.closest?.(sourceSelector);
     if(pinned)return;
     if(target)show(target);
     else if(active&&!active.contains(e.target))remove();
   });
   document.addEventListener('pointerout',e=>{
     if(!pinned&&active?.contains(e.target)&&!active.contains(e.relatedTarget))remove();
   });
   document.addEventListener('focusin',e=>{if(pinned)return;const target=e.target.closest?.(sourceSelector);if(target)show(target);else remove();});
   document.addEventListener('focusout',e=>{if(!pinned&&active?.contains(e.target)&&!active.contains(e.relatedTarget))remove();});
   document.addEventListener('click',e=>{
     const target=e.target.closest?.(sourceSelector);
     if(target){
       if(e.target.closest?.('.p70-tip > summary'))e.preventDefault();
       if(active===target&&pinned)remove();
       else show(target,true);
     }else if(pinned)remove();
   },true);
   document.addEventListener('keydown',e=>{if(e.key==='Escape')remove();});
   window.addEventListener('scroll',()=>{if(active)position();},{passive:true});
   window.addEventListener('resize',()=>{if(active)position();});
 }
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',ready);else ready();
})();
