const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
const reply=(data,status=200)=>Response.json(data,{headers,status});
const active="state='live' OR (state='trial' AND created>?)";
const lifetime=120000;
function service(req,field){
  // The private Sites gateway authenticates service requests before dispatch.
  return req.method==='POST' && req.headers.get(field)==='1' && !req.headers.has('Origin') &&
    !req.headers.has('oai-authenticated-user-id') && !req.headers.has('Sec-Fetch-Site');
}
async function currentUI(db,now){
  return await db.prepare('SELECT id,digest,body,revision,state FROM dashboard_releases WHERE '+active+
    ' ORDER BY id DESC LIMIT 1').bind(now-lifetime).first() || {id:0,digest:build,body:template,state:'embedded'};
}
async function history(db,now){
  const rows=await db.prepare('SELECT revision,digest,created,state FROM dashboard_releases ORDER BY id DESC LIMIT 8').all();
  return rows.results.map(r=>({revision:r.revision,build:r.digest,at:r.created,
    state:r.state==='trial'&&r.created<=now-lifetime?'rollback':r.state}));
}
async function deploy(req,db,now){
  if(!service(req,'X-Workbench-Release')) return reply({error:'Service access required'},403);
  const raw=await req.text();
  if(raw.length>400000)return reply({error:'Oversize'},413);
  let d;
  try{d=JSON.parse(raw)}catch{return reply({error:'Invalid release'},400)}
  const bad=()=>reply({error:'Invalid release'},400);
  if(!d||!Number.isSafeInteger(d.id)||!(/^[a-f0-9]{40}$/).test(d.revision))return bad();
  if(d.action==='stage'){
    const page=d.template;
    if(typeof page!=='string'||!page.startsWith('<!doctype html>')||
       !['/*BUILD*/','/*DATA*/','/*DELIVERY*/'].every(m=>page.split(m).length===2))return bad();
    const bytes=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(page));
    const digest=Array.from(new Uint8Array(bytes)).map(n=>n.toString(16).padStart(2,'0')).join('').slice(0,16);
    if(d.digest!==digest)return bad();
    // Compare and swap the active revision. A crash leaves at most a two-minute trial.
    const trial=await db.prepare("INSERT INTO dashboard_releases (revision,digest,created,state,body) "+
      "SELECT ?,?,?,'trial',? WHERE COALESCE((SELECT id FROM dashboard_releases WHERE "+active+
      " ORDER BY id DESC LIMIT 1),0)=? AND NOT EXISTS (SELECT 1 FROM dashboard_releases WHERE state='trial' AND created>?) RETURNING id")
      .bind(d.revision,digest,now,page,now-lifetime,d.id,now-lifetime).first();
    return trial?reply(trial):reply({error:'Deployment changed'},409);
  }
  if(!['confirm','rollback'].includes(d.action))return bad();
  const result=await db.prepare("UPDATE dashboard_releases SET state=? WHERE id=? AND revision=? AND state='trial' AND created>? RETURNING id")
    .bind(d.action==='confirm'?'live':'rollback',d.id,d.revision,now-lifetime).first();
  if(!result)return reply({error:'Trial expired'},409);
  await db.prepare("UPDATE dashboard_releases SET body=NULL WHERE body IS NOT NULL AND state!='trial' "+
    "AND id NOT IN (SELECT id FROM dashboard_releases WHERE state='live' ORDER BY id DESC LIMIT 2)").run();
  return reply(result);
}
export default {
 async fetch(request,env,ctx){
   const path=new URL(request.url).pathname;
   const db=env.DB, now=Date.now();
   ctx.waitUntil(db.prepare("INSERT INTO daily_usage(day, requests) VALUES(date('now'),1) ON CONFLICT(day) DO UPDATE SET requests=requests+1").run());
   if(path==='/release')return deploy(request,db,now);
   if(path==='/sync' && request.method==='POST'){
     if(!service(request,'X-Workbench-Sync'))return reply({error:'Service access required'},403);
     const body=await request.text();
     if(body.length>1500000) return reply({error:'Snapshot too large'},413);
     let d;
     try{ d=JSON.parse(body) }catch{ return reply({error:'Invalid JSON'},400) }
     if(!Number.isSafeInteger(d?.version) || d.version<=0 || !d.asOf ||
        !['features','decisions','branches','releases'].every(k=>Array.isArray(d[k])) ||
        !d.releases.every(r=>r.gates && r.mod && Array.isArray(r.blocked) && Array.isArray(r.pending)))
       return reply({error:'Invalid snapshot'},400);
     await db.prepare('INSERT INTO snapshots(id, version, body) VALUES(1,?,?) ON CONFLICT(id) DO UPDATE SET version=excluded.version, body=excluded.body WHERE excluded.version>snapshots.version').bind(d.version,body).run();
     return reply(await db.prepare('SELECT version FROM snapshots WHERE id=1').first());
   }
   if(request.method!=='GET') return reply({error:'Method not allowed'},405);
   if(path==='/favicon.ico') return new Response(null,{status:204});
   if(!['/','/version'].includes(path)) return reply({error:'Not found'},404);
   const ui=await currentUI(db,now);
   const releases=await history(db,now);
   if(path==='/version') return reply({version:0,...await db.prepare('SELECT version FROM snapshots WHERE id=1').first(),
     build:ui.digest,id:ui.id,revision:ui.revision,state:ui.state,history:releases});
   const current=await db.prepare('SELECT body FROM snapshots WHERE id=1').first();
   const body=current?.body || JSON.stringify({features:[],decisions:[],branches:[],releases:[],version:0,asOf:null});
   const html=ui.body.replace('/*BUILD*/',ui.digest).replace('/*DELIVERY*/',()=>JSON.stringify(releases))
     .replace('/*DATA*/',()=>body.replaceAll('<','\\u003c'));
   return new Response(html,{headers:{...headers,'Content-Type':'text/html; charset=utf-8'}});
 }
}
