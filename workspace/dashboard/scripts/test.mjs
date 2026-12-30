import {DatabaseSync} from 'node:sqlite';
import fs from 'node:fs';
import assert from 'node:assert/strict';
import worker from '../worker/index.js';
const db=new DatabaseSync(':memory:');
db.exec(fs.readFileSync('drizzle/0000_workbench.sql','utf8'));
db.exec(fs.readFileSync('drizzle/0001_dashboard.sql','utf8'));
const env={DB:{prepare(sql){
 const q=db.prepare(sql);
 let args=[];
 return {bind(...a){args=a;return this},run(){return q.run(...args)},first(){return q.get(...args)},all(){return {results:q.all(...args)}}};
}}};
const ctx={waitUntil(){}};
const run=(path,init)=>worker.fetch(new Request('https://site.test'+path,init),env,ctx);
const put=(version,headers={})=>run('/sync',{method:'POST',headers:{'X-Workbench-Sync':'1',...headers},body:JSON.stringify({version,asOf:new Date().toISOString(),features:['brine','riverside'].map(mod=>({mod,branch:'feature/check',stage:'active'})),decisions:[],branches:[],releases:[],test:'</script><img src=x>'})});
assert.equal((await put(12,{Origin:'https://site.test'})).status,403);
assert.equal((await put(12,{'oai-authenticated-user-id':'visitor'})).status,403);
assert.equal((await put(10)).status,200);
assert.equal((await (await put(5)).json()).version,10);
const status=await (await run('/version')).json();
assert.equal(status.version,10);
assert.match(status.build,/^[a-f0-9]{16}$/);
const html=await (await run('/')).text();
assert(!html.includes('</script><img'));
assert.equal(db.prepare('select sum(requests) as n from daily_usage').get().n,6);
const script=html.split('<script>')[1].split('</script>')[0];
assert(script.includes('setInterval(checkVersion,30000)'));
new Function(script);
assert(script.includes("const siteBuild='"+status.build+"'"));
assert(script.includes('function renderMap('));
const projects=new Function('data',script.slice(script.indexOf('const names='),script.indexOf('for (const mod of'))+'return {names,mods}').call(null,JSON.parse(script.split('const data = ')[1].split(';')[0]));

for(const [key,label] of [['brine','Brine'],['riverside','Riverside'],['minecraft-workspace','Workbench']]){
  assert(projects.mods.has(key));
  assert.equal(projects.names[key],label);
}
console.log('Worker checks passed');

const rev='a'.repeat(40);
const post=(d,extra={})=>run('/release',{method:'POST',headers:{'X-Workbench-Release':'1',...extra},body:JSON.stringify(d)});
const version=async()=>await (await run('/version')).json();
const stage=async(id,label)=>{
 const template='<!doctype html>'+label+' /*BUILD*/ /*DELIVERY*/ /*DATA*/';
 const digest=(await import('node:crypto')).createHash('sha256').update(template).digest('hex').slice(0,16);
 return {action:'stage',id,revision:rev,digest,template};
};
const d=await stage(0,'first');
for(const h of [{Origin:'https://site.test'},{'oai-authenticated-user-id':'owner'},{'X-Workbench-Release':'0'},{'Sec-Fetch-Site':'same-origin'}])
 assert.equal((await post(d,h)).status,403);
assert.equal((await post({...d,digest:'wrong'})).status,400);
const first=await (await post(d)).json();
assert.equal((await post(d)).status,409);
assert.equal((await version()).build,d.digest);
assert.equal((await post({...first,revision:rev,action:'confirm'})).status,200);
const second=await (await post(await stage(first.id,'bad'))).json();
assert.equal((await post({...second,revision:rev,action:'rollback'})).status,200);
assert.equal((await version()).build,d.digest);
const orphan=await (await post(await stage(first.id,'timeout'))).json();
db.prepare('UPDATE dashboard_releases SET created=0 WHERE id=?').run(orphan.id);
assert.equal((await version()).build,d.digest);
assert.equal((await version()).history[0].state,'rollback');
assert.equal((await post({...orphan,revision:rev,action:'confirm'})).status,409);
assert.equal((await version()).version,10);
console.log('Deployment access, conflicts, confirmation, rollback and expiry passed');
