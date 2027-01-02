// The three columns group tools, mods and delivery. Connections come from the PC snapshot.
const places={
 'minecraft-toolkit':[1,2], 'minecraft-workspace':[1,5],
 hammer:[2,1], 'builders-workshop':[2,2], frenchies:[2,3], florafauna:[2,4], brine:[2,5], wands:[2,6],
 riverside:[3,3], 'quest-atlas':[3,5], 'modpack-toolkit':[3,6]
};
const labelFor=key=>names[key]||key;
const linksFor=key=>(data.network?.links||[]).filter(([a,b])=>a===key||b===key);
const releaseFor=key=>data.releases.find(r=>r.mod===key);
const promotionLabels={current:['Current','PASS'],queued:['Queued','OPEN'],verifying:['Verifying','RUNNING'],
 waiting:['Waiting for Riverside','WAITING'],installed:['Installed','PASS'],paused:['Paused','OPEN'],
 blocked:['Blocked','BLOCKED'],unknown:['Awaiting status','Unknown']};
function promotionStatus(p){
 const [label,tone]=promotionLabels[p.state]||promotionLabels.unknown;
 if(['current','installed'].includes(p.state) && p.development?.version && p.riverside && p.development.version!==p.riverside){
   return ['Version mismatch','CHANGED','Watcher reports '+label.toLowerCase()+'. Riverside has '+p.riverside+
     ' installed. Published main is '+p.development.version+'.'];
 }
 return [label,tone,p.diagnosis];
}
function markComparisonAge(){
 const checked=Date.parse(data.asOf);
 const old=!checked || Date.now()-checked>15*60*1000;
 for(const el of document.querySelectorAll('.preview-answer')){
   el.classList.toggle('past',old);
   el.title='Snapshot · '+date(data.asOf)+' · View build evidence';
 }
}
setInterval(markComparisonAge,60000);
const comparisonLabels={
 match:'Matches main',different:'Differs from main',multiple:'Multiple main builds',
 dirty:'Main has local edits',unbuilt:'No verified main build',unknown:'Main unverified',
 unavailable:'Profile unavailable',missing:'No enabled JAR',duplicate:'Duplicate JARs'
};
const buildLabel=b=>[b?.version,b?.revision?.slice(0,8)].filter(Boolean).join(' · ')||'Unavailable';
const branchStates={match:'Matches',different:'Differs',multiple:'Multiple builds',
 dirty:'Local edits',unbuilt:'No verified build',unknown:'Unverified'};
function profileFacts(label,version,c={}){
 const {main,branches=[],matches=[]}=c;
 const answer=comparisonLabels[c.state]||'Comparison unavailable';
 const revisions=[...new Set(matches.map(m=>m.revision))];
 const installed=[version,revisions.length===1?revisions[0].slice(0,8):
   revisions.length?revisions.length+' matching revisions':null].filter(Boolean).join(' · ');
 const notes=[], evidence=[];
 if(c.sha512) evidence.push([label+' SHA-512',c.sha512]);
 else if(c.state==='match'||c.state==='different')
   evidence.push([label+' SHA-512',c.state==='match'?'Identical to main':'Different from main']);
 for(const b of branches){
   if(b.state==='match') notes.push('Matches '+b.branch+' · '+buildLabel(b));
   for(const m of matches.filter(m=>m.branch===b.branch && m.revision!==b.revision)){
     notes.push('Matches earlier '+m.branch+' · '+m.revision.slice(0,8)+' · Tip '+buildLabel(b)+' · '+branchStates[b.state].toLowerCase());
   }
 }
 for(const m of matches){
   if(m.branch==='main' && main?.revision && m.revision!==main.revision && c.state!=='match')
     notes.push('Matches earlier main · '+m.revision.slice(0,8));
   if(m.branch!=='main' && !branches.some(b=>b.branch===m.branch) && m.revision!==main?.revision)
     notes.push('Recorded match · '+m.branch+' · '+m.revision.slice(0,8));
 }
 for(const b of branches) evidence.push([label+' · '+b.branch,[buildLabel(b),branchStates[b.state],...(b.hashes||[]).map(h=>h.slice(0,12))].join(' · ')]);
 for(const m of matches) evidence.push([label+' match',m.branch+' · '+m.revision.slice(0,12)+' · '+m.source]);
 return {label,answer,installed,notes,evidence,state:c.state};
}
function promotionFacts(p){
 const preview=profileFacts('Integration Preview',p.preview,p.comparison);
 const pack=profileFacts('Riverside',p.riverside,p.riversideComparison);
 const main=p.comparison?.main||p.riversideComparison?.main;
 const mainRow=main?['Local main',buildLabel(main)]:['Published main',buildLabel(p.development)];
 const notes=[], evidence=[mainRow];
 if(main?.revision && p.development?.revision && main.revision!==p.development.revision)
   evidence.push(['Published main',buildLabel(p.development)]);
 if(main?.hashes) evidence.push(['Main SHA-512',main.hashes.join(' · ')]);
 for(const profile of [preview,pack]){
   for(const note of profile.notes) notes.push(profile.label+' · '+note);
   evidence.push(...profile.evidence);
 }
 for(const r of p.comparison?.reviews||[]){
   const state=r.state==='match'?'Matches '+r.branch:r.state==='stale'?'Outdated':r.state==='different'?'Different build':'Unverified';
   const detail=state+' · '+buildLabel(r);
   notes.push('Feature Playtest · '+detail);
   evidence.push(['Feature Playtest',detail+(r.sha512?' · SHA-512 '+r.sha512.slice(0,12):'')]);
 }
 return {preview,pack,mainRow,notes,evidence};
}
function promotionRows(q){
 const rows=[];
 for(const node of data.network?.nodes||[]){
   const {mod,promotion:p}=node;
   if(!p || (project.value && ![mod,'riverside'].includes(project.value))) continue;
   const [status,tone,diagnosis]=promotionStatus(p);
   const {preview,pack,mainRow,notes,evidence}=promotionFacts(p);
   const terms=[preview,pack].flatMap(f=>[f.label,f.answer,f.installed]);
   if(q && ![labelFor(mod),status,diagnosis,...terms,...notes,...evidence.flat()].join(' ').toLowerCase().includes(q)) continue;
   const card=text('article','','promotion'), title=text('div','','promotion-title');
   title.append(modIcon(mod),text('b',labelFor(mod)));
   const list=text('dl');
   function column(label,value,signal){
     const item=text('div'), dd=text('dd');
     if(signal) dd.append(signal);
     if(value) dd.append(text('span',value));
     item.append(text('dt',label),dd);
     list.append(item);
   }
   function comparison({label,answer,state,installed}){
     const button=text('button',answer,'preview-answer '+(state==='match'?'PASS':'CHANGED'));
     button.setAttribute('aria-label',labelFor(mod)+' '+label+' · '+answer+' · View build evidence');
     button.onclick=()=>showNode(node);
     column(label,installed,button);
   }
   comparison(preview);
   column(...mainRow);
   comparison(pack);
   column('Promotion',null,badge(status,tone));
   card.append(title,list);
   for(const note of notes) card.append(text('p',note,'sub'));
   if(diagnosis) card.append(text('p',diagnosis,'sub'));
   if(p.retryAfter) card.append(text('p','Retry after '+date(p.retryAfter*1000),'sub'));
   rows.push(card);
 }
 return rows;
}
function deliverySignal(n){
 if(n.delivery==='rollback') return ['UI rolled back','bad'];
 if(n.delivery==='failed') return ['UI check failed','warn'];
 if(n.delivery==='pending') return ['Verifying UI','busy'];
 const live=isHosted?siteBuild:n.hosted;
 if(!n.expected||!live) return ['UI unknown','idle'];
 return n.expected===live?['UI deployed','ok']:['UI behind','warn'];
}
const evidenceStates={PASS:'Passed',FAIL:'Failed',BLOCKED:'Blocked',INTERRUPTED:'Interrupted',
 SUPERSEDED:'Inputs changed',INCOMPLETE:'Incomplete receipt',OPEN:'Unfinished',
 QUEUED:'Queued',WAITING:'Waiting',RUNNING:'Running',UNKNOWN:'Unknown result'};
const checkScope={Project:'Project checks',Full:'Full build',Iterate:'Focused build'};
const currentWork=n=>(n.active||[]).find(j=>j.current!==false);
function localProblem(n){
 if(n.check?.state==='FAIL') return n.check;
 if(n.focused?.latest && n.focused.state!=='PASS') return n.focused;
 if(n.check && n.check.state!=='PASS') return n.check;
}
function signal(n){
 if(!n.revision) return ['Checkout unavailable','warn'];
 const problem=localProblem(n);
 if(problem?.state==='FAIL') return [checkScope[problem.scope]+' failed','bad'];
 if(n.ci?.state==='Failed') return ['CI failed','bad'];
 if(n.mod==='minecraft-workspace') return deliverySignal(n);
 if(n.dirty) return ['Local edits','warn'];
 const work=currentWork(n);
 if(work) return [work.state==='OPEN'?'Check unfinished':'Check '+evidenceStates[work.state].toLowerCase(),
   work.state==='OPEN'?'warn':'busy'];
 if(problem) return [evidenceStates[problem.state],'warn'];
 if(n.check?.state==='PASS') return [checkScope[n.check.scope]+' passed','ok'];
 if(n.ci?.state==='Pending') return ['CI pending','busy'];
 if(n.ci?.state==='Passed') return ['CI passed','ok'];
 if(n.focused?.state==='PASS') return ['Focused build passed','ok'];
 if(n.ci) return ['CI incomplete','warn'];
 if(n.featureNote) return ['Feature note only','idle'];
 return ['No recorded check','idle'];
}
function projectCaption(n){
 const pin=linksFor(n.mod).find(([from,to])=>from===n.mod && to==='riverside');
 if(n.active?.some(j=>j.source!=='Direct')) return n.active.filter(j=>j.source!=='Direct').length+' in queue';
 if(n.mod==='riverside') return linksFor('riverside').length+' pinned inputs';
 if(pin) return 'Pack pin · '+pin[2];
 if(n.mod==='minecraft-toolkit') return linksFor(n.mod).length+' consumers';
 if(n.mod==='minecraft-workspace') return 'Private dashboard · '+((isHosted?siteBuild:n.hosted)||'unknown').slice(0,7);
 return n.branch+' · '+(n.revision?.slice(0,7)||'unknown');
}
function checkResult(check){
 const units=check.scope==='Project'?'checks':'targets';
 const coverage=check.target||(check.count?check.count+' '+units+(check.state==='PASS'?'':' planned'):null);
 return [evidenceStates[check.state],coverage,
   check.source==='Direct'?'Direct run':'Workbench queue',check.at&&date(check.at)].filter(Boolean).join(' · ');
}
function nextCheck(n){
 if(!n.revision) return 'Restore the registered checkout and refresh Workbench.';
 if(n.dirty) return 'Verify the intended changes from a clean commit.';
 if(localProblem(n)?.state==='FAIL') return 'Review the local check output before retrying.';
 if(n.ci?.state==='Failed') return 'Open the failed GitHub Actions run for its job results.';
 const work=currentWork(n);
 if(work) return work.state==='OPEN'?'Confirm the direct run finished, then review its receipt.':'Follow the current job in the Workbench queue.';
 if(localProblem(n)) return 'Review the local attempt and rerun the intended scope when ready.';
 if(n.mod!=='minecraft-workspace' && !n.check) return 'Run the complete Workbench check for this project to record local evidence.';
}
function showNode(n){
 const key=n.mod;
 openRecord={kind:'map',mod:key};
 openDetail('Repository map',labelFor(key));
 const release=releaseFor(key);
 const rows=[['Branch',n.branch],['Local revision',n.revision?.slice(0,12)],['Working copy',n.dirty?'Local edits':n.revision?'Clean at snapshot':'Unavailable']];
 if(n.revision){
   if(n.check) rows.push([checkScope[n.check.scope],checkResult(n.check)]);
   else if(key!=='minecraft-workspace') rows.push(['Complete local check','No receipt for this commit']);
   if(n.focused) rows.push(['Focused build',checkResult(n.focused)+(n.focused.latest?'':' · Earlier attempt')]);
   rows.push(['GitHub CI',n.ci?n.ci.state+' as of '+date(n.ci.observed*1000):'No cached result for this commit']);
   if(n.featureNote) rows.push(['Feature history','A completed feature note records work on this commit. Its results are self-reported.']);
   if(n.dirty) rows.push(['Evidence applies to','The committed revision. Local edits need their own check.']);
 }
 rows.push(['Next step',nextCheck(n)]);
 if(release) rows.push(['Release',release.status+' · '+(release.version||'Version unknown')],['Blocked by',release.blocked.join(', ')],['Pending',release.pending.join(', ')]);
 if(key==='brine' && !n.promotion){
   rows.push(['1.21.1 NeoForge',n.profile==='Matches'?'Profile JAR matches tested bytes':n.profile==='Different'?'Profile JAR differs':'No verified profile match']);
 }
 if(n.promotion){
   const p=n.promotion;
   const [status,,diagnosis]=promotionStatus(p);
   const {preview,pack,evidence}=promotionFacts(p);
   rows.unshift(...[preview,pack].map(f=>[f.label+' · 1.21.1 NeoForge',[f.answer,f.installed].filter(Boolean).join(' · ')]),
     ['Riverside promotion',status],[p.state==='blocked'?'Blocking failure':'Promotion detail',diagnosis],
     ['Retry after',p.retryAfter&&date(p.retryAfter*1000)],['Compared at',date(data.asOf)],...evidence);
 }
 if(key==='minecraft-workspace'){
   rows.push(['Dashboard',deliverySignal(n)[0]],['Hosted UI',isHosted?siteBuild:n.hosted||'Unknown'],
     ['Expected UI',n.expected||'Unknown'],['Audience','Owner only'],['Snapshot',date(data.asOf)]);
 }
 if(key==='riverside') rows.push(['Scope','Offline campaign and pack checks. Pins reflect the committed manifest.']);
 if(key==='wands') rows.push(['Targets','26.1.2 Fabric and NeoForge on playtest']);
 properties(rows);
 if(n.repository && n.revision){
   const url='https://github.com/'+n.repository+'/actions';
   const failed=n.ci?.failedRuns||[];
   for(const id of failed.length?failed:[null]){
     const link=text('a',id?'Open failed GitHub run '+id:'View GitHub runs for this commit','mapRunLink');
     link.href=id?url+'/runs/'+id:url+'?query=sha%3A'+n.revision;
     link.target='_blank';link.rel='noopener noreferrer';detail.append(link);
   }
 }
 if(key==='minecraft-workspace' && deliveries.length){
   detail.append(text('h3','Dashboard deployments'));
   let current=true;
   for(const item of deliveries){
     const line=text('div','','line');
     const result=item.state==='live'?(current?'Current':'Previous'):
       item.state==='trial'?'Verifying':'Rolled back';
     if(item.state==='live') current=false;
     line.append(text('b',result),text('code',item.revision.slice(0,8)),text('span',date(item.at),'meta'));
     detail.append(line);
   }
 }
 if(n.active?.length) detail.append(text('h3','Pending local attempts'));
 for(const j of n.active||[]){
   const input=j.current===false?(j.revision===n.revision?'With local edits':'Different revision'):'This commit';
   detail.append(text('p',checkScope[j.scope]+' · '+checkResult(j)+' · '+input+' '+(j.revision||'').slice(0,8),'sub'));
 }
 const links=linksFor(key);
 if(links.length) detail.append(text('h3','Connections'));
 for(const [from,to,why] of links){
   const related=from===key?to:from;
   const target=data.network.nodes.find(r=>r.mod===related);
   if(!target) continue;
   const b=text('button','','netLink');
   b.append(modIcon(related),text('b',labelFor(related)),text('span',to==='riverside'?'Pinned '+why:why,'sub'),icon('arrow'));
   b.onclick=()=>showNode(target);detail.append(b);
 }
 const work=openWork.filter(f=>f.mod===key);
 if(work.length) detail.append(text('h3','Open work'));
 for(const f of work){
   const b=text('button',titleOf(f),'netLink');
   b.onclick=()=>showFeature(f);detail.append(b);
 }
}
let mapObserver;
function renderMap(list,q){
 mapObserver?.disconnect();
 const graph=data.network;
 if(!graph?.nodes?.length){
   get('#count').textContent='';
   list.append(text('div','Waiting for the first project snapshot from this PC.','empty'));return;
 }
 const root=text('section','','network');
 const canvas=text('div','','netCanvas');
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('aria-hidden','true');canvas.append(svg);
 const cards=new Map();
 const selected=project.value;
 const matches=new Set(graph.nodes.filter(n=>(!selected||n.mod===selected)&&
    (!q||[labelFor(n.mod),n.mod,n.revision,signal(n)[0],projectCaption(n)].join(' ').toLowerCase().includes(q))).map(n=>n.mod));
 const nearby=new Set(graph.links.filter(([a,b])=>matches.has(a)||matches.has(b)).flatMap(([a,b])=>[a,b]));
 get('#count').textContent=matches.size+' of '+graph.nodes.length+' projects';
 const guide=text('details','','mapEvidence');
 guide.append(text('summary','What do these statuses mean?'),
   text('p','Each card shows a status for the displayed commit. Open a project for its local checks, GitHub CI and delivery details.'));
 const definitions=text('dl');
 for(const [label,meaning] of [
   ['Integration Preview','The shared 1.21.1 NeoForge profile should match main. Workbench compares the enabled JAR by mod ID and SHA-512 against clean builds of local main. Equal versions can have different bytes. Select a comparison in Overview to inspect the evidence.'],
   ['Feature Playtest','An isolated build for one feature. Its result is independent of Integration Preview.'],
   ['Practice Worlds','Exercises for verified main builds run in separate worlds.'],
   ['Riverside','Riverside compares each installed JAR with the same local main build using SHA-512. Promotion tracks published versions separately. A current version can still have different bytes.'],
   ['Full build passed','The local build and unit tests passed across the recorded target matrix. A focused build covers only its selected targets.'],
   ['Project checks passed','The registered Workbench checks for that project passed locally. The checks vary by project.'],
   ['CI passed','The GitHub Actions runs Workbench observed for this commit passed. CI and local checks can report different results.'],
   ['No recorded check','Workbench has no matching result. A failure means an attempt reported a failure. Pending work is still waiting for a result.'],
   ['Feature note only','The feature history reports work on this commit. A receipt is needed to verify its scope and outcome.'],
   ['Deployment and gameplay','A deployed UI or matching installed JAR describes delivery. In-game behavior requires its own gameplay evidence.'],
 ]){
   definitions.append(text('dt',label),text('dd',meaning));
 }
 guide.querySelector('summary').prepend(icon('arrow','chevron'));
 guide.append(definitions);
 root.append(text('p','Statuses follow the displayed commit. Select a project for the evidence behind its label.','mapIntro'),guide);
 if(!matches.size){root.append(text('p','No matching project. Clear the search or choose All projects.','empty'));list.append(root);return}
 for(const [i,label] of ['Shared tools','Minecraft mods','Pack & guides'].entries()){
   const heading=text('h3',label);heading.style.gridColumn=i+1;canvas.append(heading);
 }
 for(const n of graph.nodes){
   const key=n.mod, [label,cls]=signal(n);
   const b=text('button','','netCard '+cls);
   const [col,row]=places[key]||[1,7+cards.size];
   b.style.gridArea=(row+1)+' / '+col;
   b.dataset.key=key;
   b.classList.toggle('faint',!matches.has(key)&&!nearby.has(key));
   b.classList.toggle('selected',key===selected);
   const title=text('strong',labelFor(key));title.prepend(modIcon(key));
   const info=text('span','','netInfo');
   info.append(text('span',label,'netState'),text('code',n.revision?.slice(0,7)||''));
   const sub=text('small',projectCaption(n));
   sub.title=sub.textContent;
   b.append(title,info,sub);
   b.onclick=()=>showNode(n);
   cards.set(key,b);canvas.append(b);
 }
 function draw(){
   svg.replaceChildren();
   if(!svg.clientWidth) return;
   const area=svg.getBoundingClientRect();
   function loc(el){const r=el.getBoundingClientRect();return {left:r.left-area.left,right:r.right-area.left,top:r.top-area.top,bottom:r.bottom-area.top,x:r.left-area.left+r.width/2,y:r.top-area.top+r.height/2}}
   for(const [from,to] of graph.links){
     if(!cards.has(from)||!cards.has(to)) continue;
     const a=loc(cards.get(from)),b=loc(cards.get(to));
     let path;
     if(Math.abs(a.x-b.x)>10){
       const mid=(a.right+b.left)/2;
       path='M'+a.right+' '+a.y+' C '+mid+' '+a.y+' '+mid+' '+b.y+' '+b.left+' '+b.y;
     }else if(a.y<b.y){
       path='M'+a.x+' '+a.bottom+' V'+b.top;
     }else{
       const off=from==='modpack-toolkit'?24:12;
       path='M'+a.right+' '+a.y+' h'+(off-6)+' q6 0 6 -6 V'+(b.y+off+6)+' q0 -6 -6 -6 h-'+(off-6);
     }
     const line=document.createElementNS(svg.namespaceURI,'path');
     line.setAttribute('d',path);
     line.dataset.from=from;line.dataset.to=to;
     svg.append(line);
   }
   highlight(selected);
 }
 function highlight(key){
   for(const line of svg.children){
     const hit=[line.dataset.from,line.dataset.to].includes(key);
     line.setAttribute('class',hit?'lit':key?'low':'');
   }
 }
 for(const [key,card] of cards){
   card.onmouseenter=card.onfocus=()=>highlight(key);
   card.onmouseleave=card.onblur=()=>highlight(selected);
 }
 root.append(canvas);
 const tally=graph.nodes.reduce((sum,n)=>sum+(n.active||[]).filter(j=>j.source!=='Direct').length,0);
 root.append(text('p',tally+' active queue jobs · '+graph.links.length+' connections · Pack pins come from Riverside’s manifest.','netNote'));
 list.append(root);
 draw();
 if(typeof ResizeObserver!=='undefined'){mapObserver=new ResizeObserver(draw);mapObserver.observe(canvas)}
}
