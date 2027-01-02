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
const invite={...review,id:'early',branch:'feature/mallet-obstructions',stage:'playtest',title:'Mallet obstructions',
  ask:'Draw across the hillside. Check skipped blocks.',tasks:['Finish Full'],playtest:{...review.playtest,key:'c'.repeat(32)}};
const keys='baselines benchmarks branches coverage decisions dependencies efficiency explorations integrations jobs knowledge maintenance matrix multiplayer queue receipts regressions releases reports restarts sequenceCases timings triage visuals warnings workflows';
const data={...Object.fromEntries(keys.split(' ').map(k=>[k,[]])),version:1,asOf:new Date().toISOString(),revisions:{},
  network:{nodes:[{mod:review.mod,promotion:{state:'unknown',comparison:{reviews:[
    {branch:review.branch,revision:review.revision,state:'match'},
    {branch:'feature/ordinary',revision:review.revision,state:'match'},
    {branch:'feature/unsafe',revision:review.revision,state:'match'}]}}}]},
  practice:[{mod:'hammer',name:'Hammer Proving Grounds',revision:review.revision,gaps:[],
    ready:{key,revision:'e'.repeat(40),identity:'garden',loader:'21.1.268',state:'Ready',targets:{}},
    exercises:[{title:'Quarry',station:'quarry',origin:[0,64,-8],kit:['hammer:hammer'],priority:9,asks:[],
      variants:[{action:'Mine the ore.',expect:'A tunnel opens.'}],retry:'Reset Station',changes:[],failures:[],
      checks:[],reasons:{irreversible:5}}]},
    {mod:'riverside',name:'Riverside Industrial Yard',gaps:[],exercises:[],ready:{state:'Blocked',key:'../bad'}}],
  features:[review,invite,
    {...review,id:'decision',mod:'hammer',branch:'feature/choice',stage:'decision',ask:'Which shape?',playtest:null},
    {...review,id:'withdrawn',stage:'active',branch:'feature/withdrawn',ask:'',playtest:{stale:true}},
    {...review,id:'cube',branch:'feature/rectangle-cube-review',stage:'done',title:'Rectangle/Cube'},
    {...review,id:'ordinary',branch:'feature/ordinary',title:'Other review',playtest:null},
    {...review,id:'stale',branch:'feature/stale',playtest:{stale:true}},
    {...review,id:'unsafe',branch:'feature/unsafe',playtest:{...review.playtest,key:'../other'}},
    {...review,id:'done',branch:'feature/done',stage:'done'}]};
const local=execFileSync('python',['-B','-X','utf8','-c',
  "import sys;sys.path.insert(0,'../tools');import workbench_dashboard as ui;print(ui.local())"],
  {encoding:'utf8',windowsHide:true}).replace('/*DATA*/',JSON.stringify(data));
const safe=JSON.parse(execFileSync('python',['-B','-X','utf8','-c',
  "import sys,json;sys.path.insert(0,'../tools');import workbench_site as site;print(json.dumps(site.project(json.load(sys.stdin))))"],
  {input:JSON.stringify(data),encoding:'utf8',windowsHide:true}));
safe.network={nodes:[{mod:review.mod,promotion:{state:'unknown'}}]};
const db={prepare(sql){return {bind(){return this},run:async()=>{},all:async()=>({results:[]}),
  first:async()=>sql.includes('dashboard_releases')?null:({body:JSON.stringify(safe),version:1})}}};
const hosted=await (await worker.fetch(new Request('https://site.test/'),{DB:db},{waitUntil(){}})).text();
for(const [name,html] of [['local',local],['hosted',hosted]]) for(const touch of [false,true]){
  const dom=new JSDOM(html,{runScripts:'dangerously',url:'https://site.test/',beforeParse(w){
    w.matchMedia=()=>({matches:touch});
  }});
  try{
    const w=dom.window,d=w.document;
    async function delivery(){
      const changed=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
      [...d.querySelectorAll('nav button,#filters button')].find(b=>b.textContent==='Delivery').click();
      await changed;
      assert.equal(d.querySelectorAll('.overviewTable a').length,name==='hosted'?0:1);
      d.querySelector('.deliveryToggle button:nth-child(2)').click();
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
    const nav=label=>[...d.querySelectorAll('nav button,#filters button')].find(b=>b.textContent.startsWith(label));
    const count=label=>Number(nav(label).querySelector('small').textContent);
    const go=async label=>{
      const changed=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
      nav(label).click();
      await changed;
    };
    const ready='Ready to playtest',needs='Needs your input';
    assert.equal(count(ready),1);
    assert.equal(count(needs),5);
    assert.equal(d.querySelectorAll('#board [data-feature="early"]').length,1);
    assert.ok(!d.querySelector('#board [data-feature="cube"]'));
    assert.ok(d.querySelector('[data-key="Ready to playtest"] [data-feature="early"]'));
    assert.ok(d.querySelector('[data-key="Needs your input"] [data-feature="decision"]'));
    assert.ok(!d.querySelector('[data-key="Needs your input"] [data-feature="withdrawn"]'));
    const filter=d.querySelector('#project');
    filter.value='hammer';filter.onchange();
    assert.equal(count(needs),1);assert.equal(count(ready),0);
    filter.value='';filter.onchange();
    await go(ready);
    const search=d.querySelector('#search');
    search.value='hillside';search.oninput();
    assert.equal(count(ready),1);assert.equal(count(needs),0);
    assert.equal(d.querySelectorAll('#board [data-feature]').length,1);
    assert.ok(d.querySelector('#board').textContent.includes(invite.ask));
    const early=d.querySelector('[data-feature="early"]');
    (touch?early:early.nextElementSibling).click();
    assert.ok(d.querySelector('#detail').textContent.includes(invite.ask));
    assert.match(d.querySelector('#detail').textContent,/Finish Full/);
    assert.equal(d.querySelector('#detail .ask'),null);
    for(const parent of ['#board','#detail']){
      const link=d.querySelector(parent+' .playtest a');
      if(name==='local')assert.equal(link.href,'minecraft-workbench://playtest/'+invite.playtest.key);
      else assert.equal(link,null);
    }
    await go(needs);
    assert.equal(search.value,'hillside');
    search.value='';search.oninput();
    assert.equal(d.querySelector('#board [data-feature="early"]'),null);
    assert.equal(d.querySelectorAll('#board [data-feature]').length,5);
    console.log(name,touch?'touch':'desktop','optional preview, requests, filters and details passed');
    if(name==='hosted'){
      assert.ok(!html.includes(invite.playtest.key));
      assert.equal(d.querySelectorAll('.playtest a,.practice,.launch').length,0);
      assert.ok(![...d.scripts].some(s=>s.textContent.includes('minecraft-workbench://')));
      await delivery();
      continue;
    }
    await go('Overview');
    assert.equal(d.querySelector('.practice'),null);
    await go('Practice Worlds');
    assert.equal(d.querySelectorAll('.practice a').length,1);
    assert.equal(d.querySelector('.practice a').href,'minecraft-workbench://practice/'+key);
    assert.equal(d.querySelectorAll('.practice button:disabled').length,1);
    assert.match(d.querySelector('.practice').textContent,/Reset Station/);
    assert.ok(d.querySelector('.practice').textContent.includes('--revision '+'e'.repeat(40)+' --world garden'));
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
    await go('Overview');
    check('[data-key="Needs your input"]');
    assert.match(d.querySelector('#board').textContent,/Feature Playtest changed/);
    const changed=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
    [...d.querySelectorAll('[data-view]')].find(b=>b.textContent.includes('Needs your input')).click();
    await changed;
    check('#board');
    const row=d.querySelector('[data-feature="example"]');
    if(!touch) assert.equal(row.href,'codex://threads/'+thread);
    (touch?row:row.nextElementSibling).click();
    check('#detail');
    await delivery();
    console.log(name,touch?'touch':'desktop','Overview, Needs your input, detail and fallback passed');
  }finally{dom.window.close()}
}
