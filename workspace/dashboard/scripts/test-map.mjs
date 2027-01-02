import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {readFileSync} from 'node:fs';
import worker from '../worker/index.js';
const {JSDOM}=createRequire(import.meta.url)('jsdom');
const keys=['minecraft-toolkit','minecraft-workspace','hammer','builders-workshop','frenchies','florafauna','brine','wands','riverside','quest-atlas','modpack-toolkit'];
const links=[...keys.slice(2,6).map(k=>[keys[0],k,'Embeds Java']), ...[...keys.slice(2,7),...keys.slice(9)].map(k=>[k,'riverside','1.2.3'])];
const nodes=keys.map((mod,i)=>({mod,revision:'abcdef0'.padEnd(40,'1'),branch:'main',dirty:i===4,check:i>1&&i!==7?{scope:'Full',state:i===3?'FAIL':'PASS',count:8}:null}));
const ci=state=>({state,observed:1820000000,failedRuns:state==='Failed'?[123]:[]});
nodes[0].ci=ci('Passed');
nodes[0].featureNote=true;
nodes[2].check.source='Direct';
nodes[2].active=[{state:'RUNNING',scope:'Full',count:8,revision:'b'.repeat(40),current:false}];
nodes[3].ci=ci('Passed');
nodes[4].focused={scope:'Iterate',state:'PASS',target:'1.21.1-neoforge',latest:true};
nodes[5].focused={scope:'Iterate',state:'FAIL',target:'1.21.1-neoforge',latest:true};
nodes[6].repository='jeremyepling/brine';
nodes[6].ci=ci('Failed');
nodes[6].promotion={development:{version:'0.1.14'},preview:'0.1.14',riverside:'0.1.14',state:'current',
 comparison:{state:'match',main:{version:'0.1.14'}},riversideComparison:{state:'match',main:{version:'0.1.14'}}};
nodes[8].check={scope:'Project',state:'PASS',count:3};
nodes[9].check=null;
nodes[9].active=[{state:'WAITING',scope:'Project',count:4,revision:nodes[9].revision,current:true}];
nodes[10].check=null;
nodes[10].ci=ci('Pending');
nodes[2].promotion={development:{version:'0.1.4',revision:'a'.repeat(40)},preview:'0.1.3',riverside:'0.1.2',
 state:'blocked',diagnosis:'The candidate failed and the installed pack passed.',retryAfter:1820000000};
nodes[3].promotion={development:{version:'0.2.0'},preview:'0.1.9',riverside:'0.1.8',state:'verifying'};
nodes[4].promotion={development:{version:'0.3.1'},preview:'0.3.1',riverside:'0.3.0',state:'current'};
nodes[2].promotion.comparison={state:'different',main:nodes[2].promotion.development};
nodes[3].promotion.comparison={state:'match',main:{version:'0.2.0',revision:'b'.repeat(40)}};
nodes[2].promotion.riversideComparison={state:'match',main:nodes[2].promotion.development};
nodes[2].promotion.riverside='0.1.4';
nodes[3].promotion.preview=nodes[3].promotion.riverside='0.2.0';
nodes[3].promotion.state='current';
nodes[3].promotion.riversideComparison={state:'different',main:nodes[3].promotion.comparison.main};
nodes[2].pipeline={approved:'0.7.22',pin:'0.1.4',pending:true,pinState:'different',
 times:{playable:10,full:135,installed:5614},publication:{tag:'v0.1.3',revision:'f'.repeat(40)}};
nodes[2].night={state:'superseded'};
const data={asOf:new Date().toISOString(),version:42,features:[],branches:[],decisions:[],releases:[
 {mod:'hammer',version:'0.1.4',blocked:['gameplay'],pending:[],status:'BLOCKED',
  gates:{inputs:{status:'PASS'},gameplay:{status:'FAIL',reason:'Check the drill'}}}],network:{nodes,links}};
const history=['live','rollback','live'].map((state,i)=>({state,revision:String(i).repeat(40),created:Date.now(),digest:'a'.repeat(16)}));
const db={prepare(sql){return {bind(){return this},run:async()=>{},all:async()=>({results:history}),first:async()=>sql.includes('dashboard_releases')?null:({body:JSON.stringify(data),version:42})}}};
const render=path=>worker.fetch(new Request('https://site.test'+path),{DB:db},{waitUntil(){}});
nodes[1].expected=(await (await render('/version')).json()).build;
nodes[1].hosted=nodes[1].expected;
const localPath=process.argv.find(arg=>arg.startsWith('--local='))?.slice('--local='.length);
if(localPath)Object.assign(nodes[2].promotion.comparison,{
 sha512:'c'.repeat(128),branches:[{branch:'feature/private',revision:'d'.repeat(40),version:'0.1.3',state:'different'}],
 matches:[{branch:'feature/private',revision:'e'.repeat(40),source:'Parity'}],
 reviews:[{branch:'feature/private',revision:'d'.repeat(40),state:'match'}]
});
if(localPath)Object.assign(nodes[3].promotion.riversideComparison,{
 sha512:'f'.repeat(128),matches:[{branch:'feature/pack-build',revision:'a'.repeat(40),source:'Parity'}]
});
const page=localPath?readFileSync(localPath,'utf8').replace('/*DATA*/',JSON.stringify({
 ...Object.fromEntries(('jobs reports queue matrix benchmarks regressions coverage integrations explorations warnings '+
   'workflows restarts multiplayer maintenance visuals triage sequenceCases timings knowledge baselines dependencies efficiency')
   .split(' ').map(key=>[key,[]])),revisions:Object.fromEntries(nodes.map(n=>[n.mod,n.revision])),...data,
 network:{...data.network,history:history.map(({state,created,revision})=>({state,at:created,revision}))}
})):await (await render('/')).text();
const dom=new JSDOM(page,{runScripts:'dangerously',url:'https://site.test/',pretendToBeVisual:true,beforeParse(w){
 Object.defineProperty(w.SVGElement.prototype,'clientWidth',{get:()=>960});
}});
const w=dom.window,d=w.document;
const mapSelected=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
[...d.querySelectorAll('button[data-view]')].find(button=>button.textContent.trim()==='Map').click();
await mapSelected;
assert.equal(d.querySelectorAll('.netCard').length,keys.length);
assert.match(d.querySelector('[data-key="quest-atlas"]').textContent,/Quest Atlas/);
assert.equal(d.querySelectorAll('.netCanvas>svg path').length,links.length);
const label=key=>d.querySelector(`[data-key="${key}"] .netState`).textContent;
const show=key=>{
 d.querySelector(`[data-key="${key}"]`).click();
 const words=d.querySelector('#detail').textContent;
 d.querySelector('#crumbs .parent').click();
 return words;
};
assert.equal(d.querySelector('.mapEvidence summary').textContent,'What do these statuses mean?');
d.querySelector('.mapEvidence summary').click();
assert(d.querySelector('.mapEvidence').open);
assert.match(d.querySelector('.mapEvidence').textContent,/In-game behavior requires its own gameplay evidence/);
assert.equal(label('hammer'),'Full build passed');
assert.equal(label('builders-workshop'),'Full build failed');
assert.equal(label('frenchies'),'Local edits');
assert.equal(label('florafauna'),'Focused build failed');
assert.equal(label('brine'),'CI failed');
assert.equal(label('riverside'),'Project checks passed');
assert.equal(label('quest-atlas'),'Check waiting');
assert.equal(label('modpack-toolkit'),'CI pending');
assert.equal(label('minecraft-toolkit'),'CI passed');
assert.equal(label('wands'),'No recorded check');
assert.match(show('hammer'),/Passed · 8 targets · Direct run.*Different revision/);
assert.match(show('minecraft-toolkit'),/No receipt for this commit.*GitHub CIPassed.*self-reported/);
assert.match(show('builders-workshop'),/GitHub CIPassed.*Review the local check output/);
assert.match(show('frenchies'),/Local edits need their own check/);
assert.match(show('wands'),/No receipt for this commit.*No cached result for this commit/);
d.querySelector('[data-key="brine"]').click();
const brineDetails=d.querySelector('#detail').textContent;
assert.match(brineDetails,/Open failed GitHub run 123/);
assert.match(brineDetails,/Riverside promotionCurrent/);
assert.doesNotMatch(brineDetails,/No verified profile match/);
assert.equal(d.querySelector('a.releaseLink').href,'https://github.com/jeremyepling/brine/releases');
assert.equal(d.querySelector('.mapRunLink').href,'https://github.com/jeremyepling/brine/actions/runs/123');
d.querySelector('#crumbs .parent').click();
assert.equal(d.querySelector('[data-key="minecraft-workspace"] .netState').textContent,'UI deployed');
assert.equal(d.querySelector('#deployment').textContent,'UI deployed');
d.querySelector('#deployment').click();
assert.match(d.querySelector('#detail').textContent,/Hosted UI/);
assert.match(d.querySelector('#detail').textContent,/Current.*Rolled back.*Previous/);
assert.equal(d.querySelector('[data-key="workbench-private-site"]'),null);
d.querySelector('#crumbs .parent').click();
d.querySelector('[data-key="riverside"]').click();
assert.equal(d.querySelectorAll('.netLink').length,7);
d.querySelector('.netLink').click();
assert.equal(d.querySelector('#detail h2').textContent,'Hammer');
assert.match(d.querySelector('#crumbs').textContent,/Repository map.*Riverside.*Hammer/);
assert.match(d.querySelector('#detail').textContent,/1\.21\.1 NeoForge/);
assert.match(d.querySelector('#detail').textContent,/Blocking failure.*The candidate failed/);
d.querySelector('#crumbs .parent').click();
d.querySelector('#search').value='missing project';
d.querySelector('#search').oninput();
assert.equal(d.querySelectorAll('.netCard').length,0);
d.querySelector('#search').value='';
const navigated=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
d.querySelector('[data-view="0"]').click();
await navigated;
assert.equal(d.querySelector('.promotion'),null);
assert.doesNotMatch(d.querySelector('main').textContent,/Riverside promotion|Integration Preview/);
const delivery=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
[...d.querySelectorAll('nav button')].find(b=>b.textContent==='Delivery').click();
await delivery;
assert.equal(w.location.hash,'#delivery');
assert.doesNotMatch(d.querySelector('aside').textContent,/Branches|Releases|Worlds & modpacks/);
assert.equal(d.querySelector('dialog'),null);
assert.equal(d.querySelector('.deliveryTable'),null);
assert.match(d.querySelector('.deliveryHeadline').textContent,/0 of 4 up to date/);
assert.equal(d.querySelectorAll('.overviewTable tbody tr').length,4);
const clean={node:{mod:'hammer',promotion:{state:'current',development:{revision:'a'},comparison:{main:{revision:'a'}}},
  pipeline:{approved:'0.1',pinState:'match'},night:{state:'blocked'}},
  mainState:'Verified',preview:{state:'match'},pack:{state:'match'},tests:[]};
assert.equal(w.deliveryStep(clean)[0],'Up to date');
assert.match(w.deliveryStep(clean)[1],/nightly/);
assert.equal(w.deliveryStep({...clean,pack:{state:'different'}})[0],'Riverside differs');
assert.equal(w.deliveryStep({...clean,preview:{state:'different'}})[0],'Preview differs');
assert.equal(w.deliveryStep({...clean,mainState:'Failed'})[0],'Failed');
const uncertain={...clean,pack:{state:'unavailable'}};
assert.match(w.deliveryOverview([uncertain]).textContent,/1 installation unconfirmed/);
assert.match(w.deliveryOverview([clean,uncertain]).textContent,/1 of 1 up to date · 1 unconfirmed/);
assert.equal(w.deliveryStep({...clean,node:{...clean.node,pipeline:{pending:true}}})[0],'Install pending');
assert.match(d.querySelector('.overviewTable').textContent,/Hammer.*Blocked.*The candidate failed/);
d.querySelector('.overviewTable .official').click();
assert.equal(w.location.hash,'#delivery/release/hammer');
d.querySelector('#crumbs .parent').click();
assert.ok(d.querySelector('.overviewTable'));
d.querySelector('.deliveryToggle button:nth-child(2)').click();
assert.match(d.querySelector('.deliveryTotals').textContent,/Ready for release0 \/ 1/);
assert.match(d.querySelector('.readiness').textContent,/Hammer.*BLOCKED/);
const promotions=d.querySelector('.deliveryTable');
promotions.querySelector('button[aria-label^="Hammer Official release"]').click();
assert.equal(w.location.hash,'#delivery/release/hammer');
assert.ok(d.querySelector('main.reading'));
assert.match(d.querySelector('#crumbs').textContent,/Workbench.*Delivery.*Hammer releases/);
assert.match(d.querySelector('#detail').textContent,/v0\.1\.3.*Release readiness.*Check the drill/);
d.querySelector('#crumbs .parent').click();
assert.equal(w.location.hash,'#delivery');
assert.equal(d.querySelector('main.reading'),null);
d.querySelector('.readiness .release').click();
assert.equal(w.location.hash,'#delivery/release/hammer');
d.querySelector('#crumbs .parent').click();
assert.equal(promotions.querySelectorAll('.promotion').length,4);
assert.match(promotions.textContent,/Hammer.*Differs from main0\.1\.3.*Pack 0\.7\.22.*Install pending.*Matches main0\.1\.4.*Differs from pin/);
assert.match(promotions.textContent,/Published v0.1.3.*Superseded.*Blocked/);
assert.match(promotions.textContent,/Playable 10sFull 2m 15sInstall time 1h 33m 34s/);
assert.match(promotions.textContent,/The candidate failed and the installed pack passed\..*Retry after/);
assert.match(promotions.textContent,/Frenchies.*Version mismatch.*Riverside has 0\.3\.0 installed\. Published main is 0\.3\.1\./);
assert.match(promotions.textContent,/Matches main0\.2\.0.*Differs from main0\.2\.0.*Current/);
promotions.querySelector('button[aria-label^="Block & Brush Riverside installed"]').click();
assert.match(d.querySelector('#detail').textContent,/Riverside · 1.21.1 NeoForgeDiffers from main · 0\.2\.0.*Riverside promotionCurrent/);
if(localPath){
 assert.match(d.querySelector('#detail').textContent,/Riverside · Recorded match · feature\/pack-build · aaaaaaaa/);
 assert.match(d.querySelector('#detail').textContent,/Riverside SHA-512f{128}.*Riverside matchfeature\/pack-build/);
}else assert.doesNotMatch(d.querySelector('#detail').textContent,/feature\/pack-build|f{128}/);
d.querySelector('#crumbs .parent').click();
assert.match(promotions.textContent,/Comparison unavailable/);
promotions.querySelector('.preview-answer').click();
assert.match(d.querySelector('#detail').textContent,/Integration Preview · 1.21.1 NeoForgeDiffers from main/);
if(localPath){
 assert.match(d.querySelector("#detail").textContent,/Matches earlier feature\/private · eeeeeeee · Tip 0.1.3 · dddddddd/);
 assert.match(d.querySelector("#detail").textContent,/Feature Playtest · Matches feature\/private/);
 assert.match(d.querySelector('#detail').textContent,/Preview SHA-512c{128}.*feature\/private.*Differs/);
}else assert.doesNotMatch(promotions.textContent,/feature\/private/);
d.querySelector('#crumbs .parent').click();
w.Date.now=()=>Date.parse(data.asOf)+60*60*1000;
w.markComparisonAge();
assert.equal(promotions.querySelectorAll('.preview-answer.past').length,8);
d.querySelector('#search').value='candidate failed';
d.querySelector('#search').oninput();
assert.equal(d.querySelectorAll('.promotion').length,1);
assert.match(d.querySelector('.promotion').textContent,/Hammer/);
d.querySelector('.deliveryToggle button:last-child').click();
assert.equal(d.querySelectorAll('.deliveryGraph').length,1);
assert.equal(d.querySelectorAll('.stage').length,8);
assert.match(d.querySelector('[data-stage=pack]').getAttribute('aria-label'),/From Riverside approved/);
assert.match(d.querySelector('[data-stage=release]').getAttribute('aria-label'),/From Verified main/);
assert.match(d.querySelector('.deliveryGraph').textContent,/Published v0.1.3.*Superseded.*Blocked.*Install time 1h 33m 34s/);
d.querySelector('[data-stage=pack] button').click();
assert.match(d.querySelector('#detail').textContent,/Riverside approvalPack 0.7.22/);
d.querySelector('#crumbs .parent').click();
d.querySelector('[data-stage=release] button').click();
assert.match(d.querySelector('#detail').textContent,/Release readiness/);
const back=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
w.history.back();
await back;
assert.equal(d.querySelector('#search').value,'candidate failed');
assert.equal(d.querySelectorAll('.deliveryGraph').length,1);
const forward=new Promise(resolve=>w.addEventListener('hashchange',resolve,{once:true}));
w.history.forward();
await forward;
assert.match(d.querySelector('#detail').textContent,/Release readiness/);
d.querySelector('#crumbs .parent').click();
assert.equal(d.querySelectorAll('.deliveryGraph').length,1);
d.querySelector('.deliveryToggle button:nth-child(2)').click();
assert.equal(d.querySelectorAll('table.deliveryTable tbody').length,1);
w.close();
console.log(`${localPath?'Local':'Hosted'} Map checks passed`);
if(process.argv.includes('--preview')){
 const http=await import('node:http');
 const server=http.createServer(async(req,res)=>{
  const response=await render(req.url);
  res.writeHead(response.status,Object.fromEntries(response.headers));
  res.end(await response.text());
 });
 server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port+'/#delivery'));
 setTimeout(()=>server.close(),600000);
}
