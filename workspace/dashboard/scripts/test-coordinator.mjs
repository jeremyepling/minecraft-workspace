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
const dom=new JSDOM(html.replace('/*DATA*/',JSON.stringify(data)),{runScripts:'dangerously',url:'https://local.test/',
  beforeParse(w){w.matchMedia=()=>({matches:false});}});
try {
 const d=dom.window.document;
 assert.equal(d.querySelector('#board a.chat').href,'codex://threads/'+thread);
 const header=d.querySelector('#board a.chat').parentElement;
 assert.match(header.textContent,/1 ready/);
 assert.doesNotMatch(header.textContent,/6 of 2|feature slots/i);
 for(const title of ['Suggested next','Waiting','Ideas','Parked'])
   assert.ok(d.querySelector('#board [data-key="'+title+'"]'),title);
 assert.match(d.querySelector('#board').textContent,/Waiting for an earlier feature/);
 assert.equal(d.querySelectorAll('#board .issue').length,4);
 console.log('Local coordinator link, grouped plans and waiting reason passed');
} finally {dom.window.close()}
