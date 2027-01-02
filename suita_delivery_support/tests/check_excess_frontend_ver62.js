/* DOM contract test using the actual UI and fresh solver histories, not a visual browser test. */
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),cp=require('node:child_process'),path=require('node:path');
const rootPath=path.join(__dirname,'..');
const data=JSON.parse(cp.execFileSync('python',['-c','import json;from example_replan import example_demo_presets;print(json.dumps(example_demo_presets()))'],{cwd:rootPath,encoding:'utf8'}));
const resultLines=(process.argv[2]?fs.readFileSync(process.argv[2],'utf8'):cp.execFileSync('python',['tests/check_excess_ver62.py'],{cwd:rootPath,encoding:'utf8'})).split('\n').filter(x=>x.startsWith('{'));
const histories=Object.fromEntries(resultLines.map(s=>{const r=JSON.parse(s);return [r.priority,r]}));
const elements=new Map();
class El{
  constructor(id){this.id=id;this.dataset={};this.hidden=true;this.disabled=false;this.innerHTML='';this.textContent='';this.value='';this.parentElement=null;this.listeners={};this.classList={toggle(){}};this.style={setProperty(){}};this.attrs={};}
  setAttribute(k,v){this.attrs[k]=v;}
  addEventListener(k,v){this.listeners[k]=v;}
  appendChild(x){x.parentElement=this;}
  querySelectorAll(){return this.buttons||[];}
}
function el(id){if(!elements.has(id))elements.set(id,new El(id));return elements.get(id);}
const root=el('matlab-comparison');
el('r62-example-defaults').textContent=JSON.stringify(data.time.inputs);
el('r62-example-presets').textContent=JSON.stringify(data);
const selector=el('r60-case-options');
selector.buttons=Object.keys(data).map(id=>{const e=new El(id);e.dataset.case=id;return e;});
const document={getElementById:el,querySelectorAll:()=>[],addEventListener(){},activeElement:null};
const src=fs.readFileSync(path.join(rootPath,'static/matlab_comparison.js'),'utf8');
const ending='renderSupplyInputs();renderEditableGrids();resetReplenishment();render();\n})();';
assert(src.includes(ending));
const testHook=`
renderSupplyInputs();renderEditableGrids();resetReplenishment();render();
globalThis.test={state,activeCase,scheduledReplenishment,
  finish:(b,stages)=>{policy={...b,travel:DEFAULT_TRAVEL};confirmed=stages;renderFinalResults();},
  setRound:n=>{confirmed=Array.from({length:n},(_,i)=>({round:i+1,qty:[0,0,0,0,0,0],minutes:0}));resetReplenishment();}};
})();`;
const sandbox={window:{confirm:()=>true},document,console};
vm.createContext(sandbox);vm.runInContext(src.replace(ending,testHook),sandbox);
const t=sandbox.test;
const click=id=>selector.listeners.click({target:{closest:()=>selector.buttons.find(e=>e.dataset.case===id)}});
for(const id of ['time','urgency','balance']){
  click(id);const b=data[id].inputs,res=histories[id],e=res.events[0];
  assert.equal(JSON.stringify(t.state.demand),JSON.stringify(b.demand));
  assert.equal(JSON.stringify(t.state.initialStock),JSON.stringify(b.initialStock));
  assert.equal(JSON.stringify(t.state.gamma),JSON.stringify(b.gamma));
  assert.equal(t.state.fixedTarget,b.targets[0]);
  assert.equal(t.state.priority,id);
  assert.equal(el('r62-depot-stock').textContent,b.depotStock+'箱');
  assert.equal(el('r62-fleet').textContent,b.initialFleet+'台');
  assert.equal(el('r62-capacity').textContent,'積載容量：'+b.capacity+'箱／台');
  assert.equal(el('r43-final-results').hidden,true);
  assert.equal(t.activeCase(),null);
  assert.equal(el('r32-recalculate').disabled,false);
  assert.equal(el('r32-next-priority').value,id);
  assert.equal(el('r32-replenishment').value,String(data[id].replenishments[0]));
  t.setRound(1);assert.equal(t.scheduledReplenishment(),data[id].replenishments[0]);
  t.setRound(2);assert.equal(t.scheduledReplenishment(),data[id].replenishments[1]);
  t.finish(b,res.history);const note=el('r60-excess-note');
  assert.equal(el('r43-final-results').hidden,false);
  assert(!note.hidden && note.textContent.includes('第3回：避難所'+e.shelter));
  assert(note.textContent.includes('既に'+(100*e.before/e.demand)+'%')&&note.textContent.includes('さらに'+e.added+'箱')&&note.textContent.includes('他の目標未達 '+e.otherBelow.length+'か所'));
  assert(el('r43-final-rows').innerHTML.includes('<tr class="r60-excess-row"><th scope="row">避難所'+e.shelter+'</th>'));
  assert.equal((el('r45-final-charts').innerHTML.match(/<figure>/g)||[]).length,3);
}
click('time');assert.equal(el('r43-final-results').hidden,true);assert.equal(el('r60-excess-note').hidden,true);
console.log('PASS prior-above-target examples, changing stock and fleet UI, actual confirmed results & reset');
