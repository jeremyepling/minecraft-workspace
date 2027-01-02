// Exercise the PC-only view with synthetic history, never a player's dashboard.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
const {JSDOM}=createRequire(import.meta.url)('jsdom');
const html=execFileSync('python',['-B','-X','utf8','-c',
  "import sys;sys.path.insert(0,'../tools');import workbench_dashboard as ui;print(ui.local())"],
  {encoding:'utf8',windowsHide:true});
const keys='baselines benchmarks branches coverage decisions dependencies efficiency explorations integrations jobs knowledge maintenance matrix multiplayer queue receipts regressions releases reports restarts sequenceCases timings triage visuals warnings workflows';
const thread='11111111-1111-1111-1111-111111111111';
const data={...Object.fromEntries(keys.split(' ').map(k=>[k,[]])),version:1,asOf:new Date().toISOString(),revisions:{},
  coordinator:{thread,active:Array.from({length:6},()=>({})),capacity:2},features:[]};
for(const lane of ['ready','waiting','ideas','parked']){
  const row={mod:'hammer',title:'Plan '+lane,branch:'feature/'+lane,stage:'planned',lane,priority:'high'};
  data.features.push(row);
  data.coordinator[lane]=[{...row,reason:'Waiting for an earlier feature'}];
}
data.features.push({mod:'hammer',title:'Quiet pilot',branch:'feature/pilot',stage:'active',monitoring:true});
data.features.push({mod:'hammer',title:'feature/unclaimed',branch:'feature/unclaimed',stage:'active',thread});
const dom=new JSDOM(html.replace('/*DATA*/',JSON.stringify(data)),{runScripts:'dangerously',url:'https://local.test/',
  beforeParse(w){w.matchMedia=()=>({matches:false});}});
try {
 const d=dom.window.document;
 assert.equal(d.querySelector('#board a.chat').href,'codex://threads/'+thread);
 const header=d.querySelector('#board .attention');
 assert.equal(d.querySelector('#board').firstElementChild,header);
 assert.match(header.textContent,/1 required · 1 suggested/);
 assert.match(header.textContent,/Set a goal.*Suggested next/);
 assert.doesNotMatch(d.querySelector('aside').textContent,/Upcoming|Parked|Current|Needs your input/);
 assert.doesNotMatch(header.textContent,/6 of 2|feature slots/i);
 for(const title of ['Needs your input','Waiting','Ideas'])
   assert.ok(d.querySelector('#board [data-key="'+title+'"]'),title);
 assert.match(d.querySelector('#board').textContent,/Waiting for an earlier feature/);
 assert.equal(d.querySelectorAll('#board .issue').length,4);
 assert.doesNotMatch(d.querySelector('#board').textContent,/Plan parked|Quiet pilot/);
 const changed=new Promise(resolve=>dom.window.addEventListener('hashchange',resolve,{once:true}));
 const mobile=d.querySelector('#statusFilter');
 mobile.value=[...mobile.options].find(o=>o.textContent==='Parked').value;
 mobile.dispatchEvent(new dom.window.Event('change'));
 await changed;
 assert.equal(mobile.selectedOptions[0].textContent,'Parked');
 assert.equal(d.querySelectorAll('#board .issue').length,1);
 assert.match(d.querySelector('#board').textContent,/Plan parked/);
 const current=new Promise(resolve=>dom.window.addEventListener('hashchange',resolve,{once:true}));
 [...d.querySelectorAll('nav button,#filters button')].find(b=>b.textContent.startsWith('Current')).click();
 await current;
 assert.match(d.querySelector('#board [data-key="Monitoring"]').textContent,/Quiet pilot/);
 console.log('Local coordinator link, grouped plans and waiting reason passed');
} finally {dom.window.close()}
