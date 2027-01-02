// Synthetic two-area register. Never open a real conversation or query a live checkout.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {createRequire} from 'node:module';
const {JSDOM}=createRequire(import.meta.url)('jsdom');
const html=execFileSync('python',['-B','-X','utf8','-c',
  "import sys;sys.path.insert(0,'../tools');import workbench_dashboard as ui;print(ui.local())"],
  {encoding:'utf8',windowsHide:true});
const keys='baselines benchmarks branches coverage decisions dependencies efficiency explorations integrations jobs knowledge maintenance matrix multiplayer queue receipts regressions releases reports restarts sequenceCases timings triage visuals warnings workflows';
const thread='11111111-1111-1111-1111-111111111111', mc='22222222-2222-2222-2222-222222222222';
const mod='general-example';
const item={mod,general:true,title:'Sample fit test',branch:'trial',stage:'review',ask:'Does it pivot?',thread};
const plan={ideas:[],waiting:[],ready:[],parked:[]};
const data={...Object.fromEntries(keys.split(' ').map(k=>[k,[]])),version:1,asOf:new Date().toISOString(),revisions:{},
 coordinator:{...plan,thread:mc},features:[{mod:'hammer',branch:'hammer-feature',title:'Sample mining',stage:'active'}],
 general:{coordinator:{...plan,thread},projects:[{mod,name:'Test workshop',root:'example',thread}],
 branches:[{mod,branch:'main',local:'12345678',tip:'12345678',dirty:true,status:'At base',base:'main'}],
 features:[item,{...item,branch:'past',stage:'done',title:'Sample finished'}]}};
for(const area of ['all','minecraft','general']){
 const errors=[];
 const dom=new JSDOM(html.replace('/*DATA*/',JSON.stringify(data)),{runScripts:'dangerously',url:'https://local.test/?area='+area,
   beforeParse(w){w.matchMedia=()=>({matches:false});w.onerror=message=>errors.push(message)}});
 try {
   const w=dom.window,d=w.document,b=d.querySelector('#board');
   assert.deepEqual(errors,[]);
   assert.equal(d.querySelector('aside [data-area]'),null);
   assert.deepEqual([...d.querySelectorAll('main .controls [data-area]')].map(el=>el.dataset.area),
     ['all','general','minecraft']);
   assert.equal(d.querySelector('main .areas [aria-pressed=true]').dataset.area,area);
   assert.equal(b.textContent.includes('Sample fit test'),area!=='minecraft');
   assert.equal(b.textContent.includes('Sample mining'),area!=='general');
   assert.equal(b.textContent.includes('General Coordinator'),area!=='minecraft');
   assert.equal(b.textContent.includes('Minecraft Coordinator'),area!=='general');
   assert.equal(!!d.querySelector('[data-mod="hammer"]'),area!=='general');
   assert.equal(!!d.querySelector('[data-mod="general-example"]'),area!=='minecraft');
   const groups=[...d.querySelectorAll('#teams details')];
   assert.deepEqual(groups.map(g=>g.querySelector('summary').textContent),
     area==='all'?['Minecraft','General']:[area==='general'?'General':'Minecraft']);
   groups[0].querySelector('summary').click();
   assert.ok(!groups[0].open && (groups.length===1 || groups[1].open));
   groups[0].querySelector('summary').click();
   if(area==='minecraft')continue;
   assert.ok(b.querySelector('a[href="codex://threads/'+thread+'"]'));
   assert.equal(b.querySelector('.projectTiles'),null);
   assert.equal(b.firstElementChild.dataset.key,'Needs your input');
   d.querySelector('[data-mod="general-example"]').click();
   b.querySelector('.projectInfo button').click();
   assert.match(w.location.hash,/\/branch\/general-example\//);
   d.querySelector('#crumbs .parent').click();
   b.querySelector('.linked button').click();
   assert.match(d.querySelector('#detail').textContent,/Does it pivot/);
   d.querySelector('#crumbs .parent').click();
   assert.doesNotMatch(b.textContent,/Sample mining|Practice Worlds/);
   for(const [label,word] of [['History','Sample finished'],['Needs your input','Sample fit test']]){
     const nav=[...d.querySelectorAll('nav button,#filters button')].find(el=>el.textContent.startsWith(label));
     w.location.hash=nav.dataset.view;w.onhashchange();
     assert.ok(b.textContent.includes(word),label+' '+b.textContent);
   }
   const input=d.querySelector('#search');
   input.value='unrelated';input.dispatchEvent(new w.Event('input'));
   assert.doesNotMatch(b.textContent,/Sample fit test/);
   assert.deepEqual(errors,[]);
 } finally {dom.window.close()}
}
console.log('Private project scopes, conversations, branch, history and search passed');
