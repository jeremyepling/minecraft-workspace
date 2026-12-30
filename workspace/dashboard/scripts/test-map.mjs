import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import worker from '../worker/index.js';
const {JSDOM}=createRequire(import.meta.url)('jsdom');
const keys=['minecraft-toolkit','minecraft-workspace','hammer','builders-workshop','frenchies','florafauna','brine','wands','riverside','quest-atlas','modpack-toolkit'];
const links=[...keys.slice(2,6).map(k=>[keys[0],k,'Embeds Java']), ...[...keys.slice(2,7),...keys.slice(9)].map(k=>[k,'riverside','1.2.3'])];
const nodes=keys.map((mod,i)=>({mod,revision:'abcdef0'.padEnd(40,'1'),branch:'main',dirty:i===4,check:i>1&&i!==7?{scope:'Full',state:i===3?'FAIL':'PASS',count:8}:null}));
nodes[2].active=[{state:'RUNNING',scope:'Full',revision:'abc1234'}];
const data={asOf:new Date().toISOString(),version:42,features:[],branches:[],decisions:[],releases:[],network:{nodes,links}};
const db={prepare(sql){return {bind(){return this},run:async()=>{},all:async()=>({results:[]}),first:async()=>sql.includes('dashboard_releases')?null:({body:JSON.stringify(data),version:42})}}};
const render=path=>worker.fetch(new Request('https://site.test'+path),{DB:db},{waitUntil(){}});
nodes[1].expected=(await (await render('/version')).json()).build;
const html=await (await render('/')).text();
const dom=new JSDOM(html,{runScripts:'dangerously',url:'https://site.test/#7',pretendToBeVisual:true,beforeParse(w){
 w.HTMLDialogElement.prototype.showModal=function(){this.open=true};
 w.HTMLDialogElement.prototype.close=function(){this.open=false};
 Object.defineProperty(w.SVGElement.prototype,'clientWidth',{get:()=>960});
}});
const w=dom.window,d=w.document;
assert.equal(d.querySelectorAll('.netCard').length,keys.length);
assert.match(d.querySelector('[data-key="quest-atlas"]').textContent,/Quest Atlas/);
assert.equal(d.querySelectorAll('.netCanvas>svg path').length,links.length);
assert.equal(d.querySelector('.netCard.busy').dataset.key,'hammer');
assert.equal(d.querySelector('[data-key="minecraft-workspace"] .netState').textContent,'UI deployed');
assert.equal(d.querySelector('#deployment').textContent,'UI deployed');
d.querySelector('#deployment').click();
assert.match(d.querySelector('#detail').textContent,/Hosted UI/);
assert.equal(d.querySelector('[data-key="workbench-private-site"]'),null);
d.querySelector('dialog').close();
d.querySelector('[data-key="riverside"]').click();
assert.equal(d.querySelectorAll('.netLink').length,7);
d.querySelector('.netLink').click();
assert.equal(d.querySelector('#detail h2').textContent,'Hammer');
d.querySelector('dialog').close();
d.querySelector('#search').value='missing project';
d.querySelector('#search').oninput();
assert.equal(d.querySelectorAll('.netCard').length,0);
w.close();
console.log('Map checks passed');
if(process.argv.includes('--preview')){
 const http=await import('node:http');
 const server=http.createServer(async(req,res)=>{
  const response=await render(req.url);
  res.writeHead(response.status,Object.fromEntries(response.headers));
  res.end(await response.text());
 });
 server.listen(0,'127.0.0.1',()=>console.log('http://127.0.0.1:'+server.address().port+'/#7'));
 setTimeout(()=>server.close(),600000);
}
