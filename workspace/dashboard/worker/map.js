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
 for(const b of branches) evidence.push([label+' · '+b.branch,[buildLabel(b),branchStates[b.state],...(b.hashes||[])].join(' · ')]);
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
   evidence.push(['Feature Playtest',detail+(r.sha512?' · SHA-512 '+r.sha512:'')]);
 }
 return {preview,pack,mainRow,notes,evidence};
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
     ['Retry after',p.retryAfter&&date(p.retryAfter*1000)],['Compared at',date(data.asOf)],...evidence,...deliveryEvidence(n));
 }
 if(key==='minecraft-workspace'){
   rows.push(['Dashboard',deliverySignal(n)[0]],['Hosted UI',isHosted?siteBuild:n.hosted||'Unknown'],
     ['Expected UI',n.expected||'Unknown'],['Audience','Owner only'],['Snapshot',date(data.asOf)]);
 }
 if(key==='riverside') rows.push(['Nightly',nightLabel(n)+(n.night?.at?' · '+date(n.night.at):'')],['Scope','Offline campaign and pack checks. Pins reflect the committed manifest.']);
 if(key==='wands') rows.push(['Targets','26.1.2 Fabric and NeoForge on playtest']);
 properties(rows);
 if(release || n.promotion){
   const action=text('button','View release readiness','releaseLink');
   action.onclick=()=>showRelease(key);detail.append(action);
 }
 if(n.repository && n.promotion){
   const link=text('a','View official GitHub releases','releaseLink');
   link.href='https://github.com/'+n.repository+'/releases';
   link.target='_blank';link.rel='noopener noreferrer';detail.append(link);
 }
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

// Delivery is a second view of the same comparisons and receipts used in Map.
const elapsedLabel=s=>Number.isInteger(s)&&s>=0?
 [s>=3600?Math.floor(s/3600)+'h':'',s>=60?Math.floor(s/60)%60+'m':'',s%60+'s'].filter(Boolean).join(' '):'Unknown';
const nightStates={pass:'Passed',review:'Review gaps',blocked:'Blocked',superseded:'Superseded',
 outside:'Outside suite',unknown:'Unknown'};
function nightLabel(n){
 return n?.mod==='brine'?'Outside suite':nightStates[n?.night?.state]||'No report';
}
function deliveryFacts(node){
 const {mod,promotion:p,pipeline:f={}}=node;
 const facts=promotionFacts(p), [status,tone,diagnosis]=promotionStatus(p);
 const main=p.comparison?.main||{}, times=f.times||{}, pub=f.publication||{};
 const check=node.check, running=node.active?.find(r=>r.current && r.scope==='Full');
 const full=main.revision && check?.revision===main.revision && check?.scope==='Full'?check?.state:null;
 const verified=full==='PASS' && Number.isInteger(times.full);
 const latestFailure=node.focused?.latest && node.focused.revision===main.revision && node.focused.state!=='PASS';
 const mainState=node.dirty?'Local edits':f.ambiguous?'Multiple builds':running?'Checking':
   latestFailure?'Check focused build':verified?'Verified':full==='SUPERSEDED'?'Superseded':full==='FAIL'?'Failed':full && full!=='PASS'?'Incomplete':
   Number.isInteger(times.playable)?'Playable only':'Unverified';
 const publication=pub.tag?'Published '+pub.tag:pub.observed?'None observed':'Unknown';
 const releaseInfo=pub.tag?(pub.revision===main.revision?'This revision':pub.revision.slice(0,8)):
   pub.observed?'GitHub · '+new Date(pub.observed).toLocaleDateString():'No observation';
 const pin=f.pinState==='match'?'Matches pin':f.pinState==='different'?'Differs from pin':'Pin unchecked';
 const approval=f.superseded?'Superseded · '+f.approved:f.approved?'Pack '+f.approved:'Unknown';
 const features=openWork.filter(a=>a.mod===mod && a.stage!=='planned');
 const tests=features.map(feature=>{
   const review=p.comparison?.reviews?.find(r=>r.branch===feature.branch && r.revision===feature.revision);
   const branch=p.comparison?.branches?.find(b=>b.branch===feature.branch && b.revision===feature.revision);
   const link=review?.state==='match' && playtest(feature)?.querySelector('a');
   const label=isHosted?'Check on PC':feature.playtest?.stale||review?.state==='stale'?'Link expired':
     link?'Current link':review?.state==='match'?'JAR matches only':review?'JAR '+review.state:'No playtest link';
   return {feature,link,label,playable:branch?.playable};
 });
 const issues=[];
 if(diagnosis) issues.push(diagnosis);
 if(f.unmatched) issues.push('Check the unmatched pending pack receipt.');
 else if(f.superseded) issues.push('Recheck the approved batch against Riverside main.');
 else if(f.pending) issues.push('Await idle installation of the approved pack.');
 else if(f.pinState==='different') issues.push('Check the installed JAR against the approved pin.');
 else if(!f.approved) issues.push('Check the pack approval receipt.');
 if(mainState!=='Verified') issues.push(running?'Wait for Full checks.':'Inspect main build evidence.');
 else if(p.development?.revision!==main.revision) issues.push('Check published main before promotion.');
 if(facts.preview.state!=='match') issues.push('Inspect Integration Preview.');
 if(facts.pack.state!=='match' && !f.pending) issues.push('Compare Riverside with main.');
 if(tests.some(t=>t.label==='Link expired')) issues.push('Request a fresh playtest link.');
 if(node.night?.state==='blocked') issues.push('Review nightly failures.');
 if(p.retryAfter) issues.push('Retry after '+date(p.retryAfter*1000));
 if(!issues.length) issues.push(({queued:'Await verification.',verifying:'Wait for pack checks.',
   paused:'Check the watcher pause.',blocked:'Review the local watcher report.',unknown:'Check watcher status.',
   waiting:'Wait for Riverside to close.'})[p.state]||'No install action.');
 return {...facts,node,tests,status,tone,issues,times,mainState,main:buildLabel(main),approval,pin,
   publication,releaseInfo,night:nightLabel(node)};
}
function deliveryEvidence(n){
 const d=deliveryFacts(n), f=n.pipeline||{}, pub=f.publication||{};
 return [['Delivery next step',d.issues.join(' ')],['Verified main',d.mainState],
   ['Riverside approval',d.approval+(f.pin?' · Pin '+f.pin:'')],['Approved revision',f.approvedRevision],
   ['Approved SHA-256',f.pinHash],['Installed SHA-256',f.jarHash],['Pin comparison',d.pin],
   ['Last pack install',f.lastInstall],['Official release',d.publication+' · '+d.releaseInfo],
   ['GitHub observation',pub.observed&&date(pub.observed)],['Release published',pub.published&&date(pub.published)],
   ['Nightly',d.night+(n.night?.at?' · '+date(n.night.at):'')+(n.night?.reused?' · Reused':'')],
   ['Nightly detail',releaseFor(n.mod)?.gates?.watch?.reason],
   ['Unavailable checks',n.night?.unavailable||null],['Main checks started',f.start&&date(f.start)],
   ['First playable',elapsedLabel(d.times.playable)],['First Full pass',elapsedLabel(d.times.full)],
   ['Riverside install',elapsedLabel(d.times.installed)],['Install receipt',f.written&&date(f.written)],
   ...d.notes.map(note=>['Build match',note])];
}
const deliveryColumns={work:'Current features',test:'Feature Playtest',main:'Verified main',preview:'Integration Preview',
 approval:'Riverside approved',pack:'Riverside installed',release:'Official release',night:'Nightly'};
function deliveryStages(d){
 const n=d.node, f=n.pipeline||{};
 const stages={};
 function stage(id,title,info,tone='',more=''){
   const button=text('button','','deliveryValue'+(['preview','pack'].includes(id)?' preview-answer':''));
   button.append(text('b',title,tone));
   for(const value of [info,more]) if(value) button.append(text('small',value));
   button.setAttribute('aria-label',[labelFor(n.mod)+' '+deliveryColumns[id],title,info,more,'View evidence'].filter(Boolean).join(' · '));
   button.onclick=id==='release'?()=>showRelease(n.mod):()=>showNode(n);
   stages[id]=button;
 }
 const work=stages.work=text('div','','featureList'), tests=stages.test=text('div','','featureList');
 for(const {feature,link,label,playable} of d.tests){
   const action=text('button',titleOf(feature));
   action.onclick=()=>showFeature(feature);
   action.title=feature.branch;
   work.append(action);
   const test=text('div');
   if(link){
     link.textContent='▶ Feature Playtest';
     test.append(link);
   }
   if(d.tests.length>1)test.append(text('span',titleOf(feature),'testName'));
   test.append(text('small',label+(Number.isInteger(playable)?' · Build '+elapsedLabel(playable):'')));
   tests.append(test);
 }
 if(!d.tests.length){
   work.append(text('small','No current features'));
   tests.append(text('small','No active review'));
 }
 stage('main',d.mainState,d.main,d.mainState==='Verified'?'PASS':d.mainState==='Failed'?'FAIL':'CHANGED');
 for(const [id,item] of [['preview',d.preview],['pack',d.pack]])
   stage(id,item.answer,item.installed,item.state==='match'?'PASS':'CHANGED',id==='pack'?[d.pin,f.lastInstall?'Last install '+f.lastInstall:''].filter(Boolean).join(' · '):'');
 stage('approval',d.approval,f.pin?'Pin '+f.pin:'No receipt',f.superseded?'CHANGED':'',f.pending?'Install pending':'');
 stage('release',d.publication,d.releaseInfo,f.publication?.tag?'PASS':'');
 stage('night',d.night,n.night?.at?new Date(n.night.at).toLocaleDateString():n.mod==='brine'?'Pack client':'',
   ({pass:'PASS',review:'CHANGED',blocked:'FAIL',superseded:'STALE'})[n.night?.state]);
 return stages;
}
function modHeading(d){
 const b=text('button','','deliveryMod');
 b.append(modIcon(d.node.mod),text('b',labelFor(d.node.mod)),icon('arrow','chevron'));
 b.onclick=()=>showNode(d.node);
 return b;
}
function deliverySummary(d){
 const summary=text('div','','deliverySummary');
 summary.append(badge('Watcher · '+d.status,d.tone),text('span',d.issues.join(' ')));
 const times=text('div','','deliveryTimes');
 times.setAttribute('role','group');
 for(const [label,key] of [['Playable','playable'],['Full','full'],['Install time','installed']]){
   const value=text('span',label+' ');
   value.append(text('b',elapsedLabel(d.times[key])));
   times.append(value);
 }
 times.setAttribute('aria-label','Elapsed time from the first main check');
 summary.append(times);
 return summary;
}
function deliveryTable(rows){
 const table=text('table','','deliveryTable');
 table.setAttribute('aria-label','Delivery by mod');
 const head=table.createTHead().insertRow();
 const columns=['work','main','preview','approval','pack','release','night'];
 for(const id of columns){
   const th=text('th',id==='work'?'Mod & features':deliveryColumns[id]);
   th.scope='col';head.append(th);
 }
 for(const d of rows){
   const body=table.createTBody(), row=body.insertRow(), stages=deliveryStages(d);
   body.className='promotion';
   const projectCell=text('th');
   projectCell.scope='row';
   projectCell.append(modHeading(d));
   projectCell.append(text('small',d.tests.length?d.tests.length+' current feature'+(d.tests.length===1?'':'s'):'No current features'));
   row.append(projectCell);
   for(const id of columns.slice(1)){
     const cell=row.insertCell();
     cell.append(text('span',deliveryColumns[id],'stageLabel'),stages[id]);
   }
   if(d.tests.length){
     const strip=body.insertRow().insertCell();
     strip.colSpan=columns.length;
     strip.className='featureStrip';
     for(let i=0;i<d.tests.length;i++){
       const pair=text('div','','featurePair');
       pair.append(stages.work.firstChild,stages.test.firstChild);
       strip.append(pair);
     }
   }
   const bottom=body.insertRow().insertCell();
   bottom.colSpan=columns.length;
   bottom.append(deliverySummary(d));
 }
 return table;
}

const dependencies={work:null,test:'work',main:'work',preview:'main',approval:'main',pack:'approval',release:'main',night:'main'};
function drawDelivery(graph){
 const box=graph.getBoundingClientRect(), svg=graph.querySelector('svg');
 if(!box.width)return;
 svg.replaceChildren();
 const vertical=getComputedStyle(graph).getPropertyValue('--stack').trim()==='1';
 const rect=id=>graph.querySelector('[data-stage="'+id+'"]').getBoundingClientRect();
 for(const [id,parent] of Object.entries(dependencies)){
   if(!parent) continue;
   const from=rect(parent), to=rect(id);
   const path=document.createElementNS(svg.namespaceURI,'path');
   const bottom=from.bottom-box.top, middle=(from.left+from.right)/2-box.left;
   const x=to.left-box.left, y=(to.top+to.bottom)/2-box.top;
   let line;
   if(vertical){
     line='M'+(x-12)+' '+bottom+' V'+y+' H'+(x-3)+' m-4 -4 l4 4 -4 4';
   }else if(to.top===from.top){
     line='M'+(from.right-box.left)+' '+y+' H'+(x-3)+' m-4 -4 l4 4 -4 4';
   }else{
     const end=(to.left+to.right)/2-box.left;
     line='M'+middle+' '+bottom+' V'+((bottom+to.top-box.top)/2)+' H'+end+' V'+(to.top-box.top-3)+' m-4 -4 l4 4 4 -4';
   }
   path.setAttribute('d',line);
   svg.append(path);
 }
}
const deliveryObserver=typeof ResizeObserver==='undefined'?null:
 new ResizeObserver(entries=>entries.forEach(e=>drawDelivery(e.target)));
function deliveryGraph(d){
 const group=text('article','','deliveryGraph promotion');
 group.setAttribute('aria-label',labelFor(d.node.mod)+' delivery dependencies');
 const graph=text('div','','stageGraph'), stages=deliveryStages(d);
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
 svg.setAttribute('aria-hidden','true');graph.append(svg);
 for(const [id,parent] of Object.entries(dependencies)){
   const item=text('section','','stage');
   item.dataset.stage=id;
   item.setAttribute('aria-label',deliveryColumns[id]+(parent?' · From '+deliveryColumns[parent]:''));
   item.append(text('span',deliveryColumns[id],'stageLabel'),stages[id]);
   graph.append(item);
 }
 group.append(modHeading(d),graph,deliverySummary(d));
 deliveryObserver?.observe(graph);
 return group;
}
function deliveryTotals(rows,releases){
 const strip=text('div','','deliveryTotals');
 function metric(title,set,match){
   const tile=text('div','');
   tile.append(text('span',title),text('strong',set.length?set.filter(match).length+' / '+set.length:'—'));
   strip.append(tile);
 }
 metric('Main verified',rows,d=>d.mainState==='Verified');
 function matches(title,key){
   const compared=rows.filter(d=>['match','different'].includes(d[key].state));
   metric(title,compared,d=>d[key].state==='match');
   if(rows.length>compared.length){
     strip.lastChild.append(text('small',(rows.length-compared.length)+' unconfirmed','sub'));
   }
 }
 matches('Preview matches main','preview');
 matches('Riverside matches main','pack');
 metric('Ready for release',releases,r=>r.status==='READY');
 return strip;
}
function deliveryStep(d){
 const n=d.node,p=n.promotion,f=n.pipeline||{},main=p.comparison?.main;
 if(p.state==='blocked')return ['Blocked',p.diagnosis?'Review the block. '+p.diagnosis:'Inspect the failed Riverside check.','problem'];
 if(f.unmatched || f.superseded)return ['Check approval',f.unmatched?'Reconcile the pending pack receipt.':'Recheck the batch against Riverside main.','problem'];
 if(d.mainState==='Checking')return ['Checking main','Wait for the current checks.'];
 if(d.mainState!=='Verified')return [d.mainState,'Check the main build before promotion.','problem'];
 if(!main?.revision || p.development?.revision!==main.revision)return ['Check main','Confirm the published revision before promotion.','problem'];
 if(p.state==='paused')return ['Paused','Check why Riverside updates are paused.','problem'];
 if(p.state==='verifying' || p.state==='queued')return [d.status,'Wait for the combined pack check.'];
 if(f.pending || p.state==='waiting')return ['Install pending','The approved update installs when Riverside closes.'];
 if(f.pinState==='different')return ['Pin mismatch','Compare the installed mod with the approved pack.','problem'];
 if(d.status==='Version mismatch')return [d.status,'Check the installed Riverside version.','problem'];
 if(d.pack.state==='different')return ['Riverside differs','Compare the installed build with main.','problem'];
 if(d.preview.state==='different')return ['Preview differs','Check the Integration Preview build.','problem'];
 if(d.pack.state!=='match' || d.preview.state!=='match'){
   const profile=d.pack.state!=='match'?'Riverside':'Integration Preview';
   return ['Unconfirmed','Verify the '+profile+' installation.','problem'];
 }
 if(!f.approved || f.pinState!=='match')return ['Unconfirmed','Check the approved pack and installation receipt.','problem'];
 if(!['current','installed'].includes(p.state))return ['Unconfirmed','Check the Riverside watcher status.','problem'];
 if(['blocked','review'].includes(n.night?.state) && releaseFor(n.mod)?.gates?.watch?.reason==='Nightly suite inputs changed')
   return ['Up to date','Recheck changed inputs on the next nightly run.','night'];
 if(n.night?.state==='blocked')return ['Up to date','Review the blocked nightly check.','night'];
 if(n.night?.state==='review')return ['Up to date','Review nightly coverage gaps.','night'];
 if(d.tests.some(t=>t.label==='Link expired'))return ['Up to date','Refresh the expired Feature Playtest link.'];
 return ['Up to date','No delivery action needed.','idle'];
}
function deliveryOverview(rows){
 const area=text('section','','deliveryOverview');
 const items=rows.map(d=>({d,step:deliveryStep(d)}));
 const synced=items.filter(x=>x.step[0]==='Up to date').length;
 const headline=text('div','','deliveryHeadline');
 const blocked=rows.filter(d=>d.node.night?.state==='blocked').length;
 const unknown=items.filter(x=>x.step[0]==='Unconfirmed').length;
 const known=items.length-unknown;
 const title=text('strong',known?synced+' of '+known+' up to date'+(unknown?' · '+unknown+' unconfirmed':''):
   unknown+(unknown===1?' installation unconfirmed':' installations unconfirmed'));
 headline.append(title);
 if(blocked){
   const link=text('button',blocked+' nightly check'+(blocked===1?'':'s')+' blocked','nightAlert');
   link.prepend(text('span','','nightDot'));
   link.onclick=()=>{deliveryMode='Table';render();get('.deliveryToggle [aria-pressed=true]').focus({preventScroll:true})};
   headline.append(link);
 }
 headline.append(text('span','Delivery compares verified main with Integration Preview and Riverside. Nightly checks run separately.','sub'));
 area.append(headline);
 const table=text('table','','overviewTable');
 table.setAttribute('aria-label','Delivery status and next steps');
 const header=table.createTHead().insertRow();
 for(const label of ['Mod','Delivery','Next step','Official release']){
   const th=text('th',label);th.scope='col';header.append(th);
 }
 const body=table.createTBody();
 for(const {d,step:[state,next,tone]} of items.sort((a,b)=>Number(b.step[2]==='problem')-Number(a.step[2]==='problem'))){
   const row=body.insertRow(), n=d.node;
   const mod=text('th','');mod.scope='row';
   const heading=modHeading(d);
   heading.append(text('small',n.promotion.comparison?.main?.version||''));
   mod.append(heading);
   for(const t of d.tests)if(t.link)mod.append(t.link);
   row.append(mod);
   const status=text('button',state,'deliveryState'+(tone==='problem'?' problem':''));
   status.onclick=()=>showNode(n);
   status.setAttribute('aria-label',labelFor(n.mod)+' · '+state+' · Delivery evidence');
   row.insertCell().append(status);
   const action=text('button',next,'deliveryNext');
   action.onclick=()=>showNode(n);
   action.setAttribute('aria-label',labelFor(n.mod)+' · '+next+' View evidence');
   const nextCell=row.insertCell();
   if(tone==='idle')nextCell.append(text('span',next,'noAction'));
   else nextCell.append(action);
   const pub=n.pipeline?.publication;
   const release=text('button',pub?.tag||(pub?.observed?'None observed':'Unknown'),'official');
   release.setAttribute('aria-label',labelFor(n.mod)+' official release and readiness');
   release.append(icon('arrow','chevron'));
   release.onclick=()=>showRelease(n.mod);
   row.insertCell().append(release);
 }
 area.append(table);
 return area;
}
function renderDelivery(list,q){
 const nodes=data.network?.nodes||[];
 const candidates=data.releases.filter(r=>!project.value||[r.mod,'riverside'].includes(project.value));
 const matchesRelease=r=>[labelFor(r.mod),r.version,r.status,...r.blocked,...r.pending,
   ...Object.values(r.gates||{}).map(g=>g.reason)].join(' ').toLowerCase().includes(q);
 const rows=nodes.filter(n=>n.promotion && (!project.value||[n.mod,'riverside'].includes(project.value)))
   .map(deliveryFacts).filter(d=>!q||candidates.some(r=>r.mod===d.node.mod && matchesRelease(r))||[labelFor(d.node.mod),...Object.values(deliveryColumns),
     ...d.tests.flatMap(t=>[titleOf(t.feature),t.feature.branch,t.label]),d.status,...d.issues,...d.notes,
     d.preview.answer,d.preview.installed,d.pack.answer,d.pack.installed,...d.evidence.flat(),
     ...deliveryStep(d).slice(0,2),...deliveryEvidence(d.node).flat()].join(' ').toLowerCase().includes(q));
 const releases=candidates.filter(r=>!q||rows.some(d=>d.node.mod===r.mod)||matchesRelease(r));
 const count=new Set([...rows.map(d=>d.node.mod),...releases.map(r=>r.mod)]).size;
 get('#count').textContent=count+' mod'+(count===1?'':'s');
 const page=text('section','','deliveryPage'), bar=text('div','','deliveryBar');
 const packNode=nodes.find(n=>n.mod==='riverside');
 const context=text('div','','deliveryContext');
 context.append(text('b','1.21.1 NeoForge'));
 if(packNode){
   const pack=text('button','Riverside nightly · '+nightLabel(packNode));
   pack.onclick=()=>showNode(packNode);context.append(pack);
 }
 const toggle=text('div','','deliveryToggle');
 toggle.setAttribute('role','group');toggle.setAttribute('aria-label','Delivery view');
 for(const name of ['Summary','Table','Graph']){
   const b=text('button',name);
   b.prepend(icon(name));
   b.setAttribute('aria-pressed',String(deliveryMode===name));
   b.onclick=()=>{
     deliveryMode=name;
     render();
     get('.deliveryToggle [aria-pressed=true]').focus({preventScroll:true});
   };
   toggle.append(b);
 }
 bar.append(context,toggle);page.append(bar);list.append(page);
 if(!count){
   page.append(text('div',q?'No matching delivery records.':'No delivery evidence for this selection.','empty'));return;
 }
 if(deliveryMode!=='Summary')page.append(deliveryTotals(rows,releases));
 if(deliveryMode==='Summary' && rows.length)page.append(deliveryOverview(rows));
 else if(deliveryMode==='Graph' && rows.length){
   page.append(text('p','Arrows show the routes a change can take. Feature Playtest is optional. Preview, nightly checks and official publication proceed independently of Riverside.','graphKey'));
   for(const d of rows)page.append(deliveryGraph(d));
 }else if(rows.length)page.append(deliveryTable(rows));
 if(releases.length){
   const fold=deliveryMode==='Summary' && rows.length;
   const section=text(fold?'details':'section','','readiness');
   const title=text(fold?'summary':'h3','Release readiness');
   if(fold){
     title.prepend(icon('arrow','chevron'));
     title.append(text('small',releases.filter(r=>r.status==='READY').length+' of '+releases.length+' ready'));
     section.open=!!q;
     section.dataset.key='Release readiness';
   }
   section.append(title,...releases.map(releaseRow));
   page.append(section);
 }
 const help=text('details','','mapEvidence deliveryHelp');
 const summary=text('summary','How to read delivery evidence');
 summary.prepend(icon('arrow','chevron'));
 help.append(summary,
   text('p','Open a mod or result for checks and evidence. The watcher tracks published main versions. Installed JARs are compared by hash with local main and the approved Riverside pin. A version alone cannot establish a match.'),
   text('p','Elapsed times start with the first recorded queue entry or direct check for this clean main revision. Playable requires a passing 1.21.1 NeoForge artifact. Full is the first complete parity pass. Installed uses the write time of the matching Riverside installation receipt for that changed input. Unknown means there is no unambiguous measurement.'),
   text('p','Feature timings use their own branch and revision. A matching isolated JAR alone cannot authorize a launch. Official releases use the last explicit GitHub observation. Nightly shows the latest completed report against its recorded inputs.'));
 page.append(help);markComparisonAge();
}
