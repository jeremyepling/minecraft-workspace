// The same synthetic review runs through the local compiler and the private Worker.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
import worker from '../worker/index.js';
const {JSDOM}=createRequire(import.meta.url)('jsdom');
const thread='11111111-1111-1111-1111-111111111111';
const key='a'.repeat(32);
const review={mod:'builders-workshop',stage:'review',branch:'feature/example',title:'Mallet preview',
  ask:'Extend a rectangle past the wall.',id:'example',revision:'b'.repeat(40),thread,
  playtest:{key,loader:'21.1.268',barrel:0}};
const keys='baselines benchmarks branches coverage decisions dependencies efficiency explorations integrations jobs knowledge maintenance matrix multiplayer queue receipts regressions releases reports restarts sequenceCases timings triage visuals warnings workflows';
const data={...Object.fromEntries(keys.split(' ').map(k=>[k,[]])),version:1,asOf:new Date().toISOString(),revisions:{},
  network:{nodes:[{mod:review.mod,promotion:{state:'unknown',comparison:{reviews:[
    {branch:review.branch,revision:review.revision,state:'match'},
    {branch:'feature/ordinary',revision:review.revision,state:'match'},
    {branch:'feature/unsafe',revision:review.revision,state:'match'}]}}}]},
  practice:[{mod:'hammer',name:'Hammer Proving Grounds',revision:review.revision,gaps:[],
    ready:{key,revision:review.revision,loader:'21.1.268',state:'Ready',targets:{}},
    exercises:[{title:'Quarry',station:'quarry',origin:[0,64,-8],kit:['hammer:hammer'],priority:9,asks:[],
      variants:[{action:'Mine the ore.',expect:'A tunnel opens.'}],retry:'Reset Station',changes:[],failures:[],
      checks:[],reasons:{irreversible:5}}]},
    {mod:'riverside',name:'Riverside Industrial Yard',gaps:[],exercises:[],ready:{state:'Blocked',key:'../bad'}}],
  features:[review,{...review,id:'ordinary',branch:'feature/ordinary',title:'Other review',playtest:null},
    {...review,id:'stale',branch:'feature/stale',playtest:{stale:true}},
    {...review,id:'unsafe',branch:'feature/unsafe',playtest:{...review.playtest,key:'../other'}},
    {...review,id:'done',branch:'feature/done',stage:'done'}]};
const local=execFileSync('python',['-B','-X','utf8','-c',
  "import sys;sys.path.insert(0,'../tools');import workbench_dashboard as ui;print(ui.local())"],
  {encoding:'utf8',windowsHide:true}).replace('/*DATA*/',JSON.stringify(data));
const db={prepare(sql){return {bind(){return this},run:async()=>{},all:async()=>({results:[]}),
  first:async()=>sql.includes('dashboard_releases')?null:({body:JSON.stringify(data),version:1})}}};
const hosted=await (await worker.fetch(new Request('https://site.test/'),{DB:db},{waitUntil(){}})).text();
for(const [name,html] of [['local',local],['hosted',hosted]]) for(const touch of [false,true]){
  const dom=new JSDOM(html,{runScripts:'dangerously',url:'https://site.test/',beforeParse(w){
    w.matchMedia=()=>({matches:touch});
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
    w.HTMLDialogElement.prototype.close=function(){this.open=false};
  }});
  try{
    const w=dom.window,d=w.document;
    async function delivery(){
      const changed=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
      [...d.querySelectorAll('nav button')].find(b=>b.textContent==='Delivery').click();
      await changed;
      for(const selector of ['.deliveryTable','.deliveryGraph']){
        const view=d.querySelector(selector);
        const links=view.querySelectorAll('a');
        assert.equal(links.length,name==='hosted'?0:1);
        if(name==='local'){
          assert.equal(links[0].href,'minecraft-workbench://playtest/'+key);
          assert.match(view.textContent,/Link expired/);
          assert.match(view.textContent,/JAR matches only/);
        }else assert.match(view.textContent,/Check on PC/);
        d.querySelector('.deliveryToggle button:last-child').click();
      }
    }
    if(name==='hosted'){
      assert.equal(d.querySelectorAll('.playtest a,.practice,.launch').length,0);
      assert.ok(![...d.scripts].some(s=>s.textContent.includes('minecraft-workbench://')));
      await delivery();
      continue;
    }
    assert.equal(d.querySelectorAll('.practice a').length,1);
    assert.equal(d.querySelector('.practice a').href,'minecraft-workbench://practice/'+key);
    assert.equal(d.querySelectorAll('.practice button:disabled').length,1);
    assert.match(d.querySelector('.practice').textContent,/Reset Station/);
    function check(selector){
      const section=d.querySelector(selector);
      const links=section.querySelectorAll('.playtest a');
      assert.equal(links.length,1);
      assert.equal(links[0].textContent,'Feature Playtest');
      assert.equal(links[0].href,'minecraft-workbench://playtest/'+key);
      assert.equal(links[0].closest('.issue'),null);
      assert.match(section.textContent,/1\.21\.1 NeoForge 21\.1\.268 · Feature world · Creative/);
      assert.match(section.textContent,/Barrel at 0 64 17/);
      assert.ok(section.textContent.includes(review.ask));
      links[0].addEventListener('click',event=>event.preventDefault());
      links[0].click();
      assert.match(section.textContent,/Allow the browser/);
    }
    check('#board');
    assert.match(d.querySelector('#board').textContent,/Feature Playtest changed/);
    const changed=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
    [...d.querySelectorAll('[data-view]')].find(b=>b.textContent.includes('Needs you')).click();
    await changed;
    check('#board');
    const row=d.querySelector('[data-feature="example"]');
    if(!touch) assert.equal(row.href,'codex://threads/'+thread);
    (touch?row:row.nextElementSibling).click();
    check('#detail');
    await delivery();
    console.log(name,touch?'touch':'desktop','Overview, Needs you, detail and fallback passed');
  }finally{dom.window.close()}
}
