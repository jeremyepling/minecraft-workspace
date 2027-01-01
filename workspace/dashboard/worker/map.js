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
     ' installed. Latest development is '+p.development.version+'.'];
 }
 return [label,tone,p.diagnosis];
}
function promotionVersions(p){
 return [['Latest development',[p.development?.version,p.development?.revision?.slice(0,8)].filter(Boolean).join(' · ')],
   ['Installed preview',p.preview],['Installed Riverside',p.riverside]].map(([label,value])=>[label,value||'Unavailable']);
}
function promotionRows(q){
 const rows=[];
 for(const {mod,promotion:p} of data.network?.nodes||[]){
   if(!p || (project.value && ![mod,'riverside'].includes(project.value))) continue;
   const [status,tone,diagnosis]=promotionStatus(p);
   const versions=promotionVersions(p);
   if(q && ![labelFor(mod),status,diagnosis,...versions.flat()].join(' ').toLowerCase().includes(q)) continue;
   const card=text('article','','promotion'), title=text('div','','promotion-title');
   title.append(modIcon(mod),text('b',labelFor(mod)),badge(status,tone));
   const list=text('dl');
   for(const [label,value] of versions){
     const item=text('div');
     item.append(text('dt',label),text('dd',value));
     list.append(item);
   }
   card.append(title,list);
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
function signal(n){
 const busy=n.active||[];
 if(busy.length) return [busy.some(b=>b.state==='RUNNING')?'Running':'Queued','busy'];
 if(n.ci?.state==='Failed') return ['CI failed','bad'];
 if(n.mod==='minecraft-workspace') return deliverySignal(n);
 if(n.dirty) return ['Local edits','warn'];
 if(!n.revision) return ['Missing','warn'];
 const check=n.check;
 if(!check) return n.ci?['CI '+n.ci.state.toLowerCase(),n.ci.state==='Passed'?'ok':'idle']:['No check','idle'];
 if(check.state==='PASS') return [check.scope==='Project'?'Checked':'Built','ok'];
 return check.state==='FAIL'?['Failed','bad']:[check.state.toLowerCase(),'warn'];
}
function projectCaption(n){
 const pin=linksFor(n.mod).find(([from,to])=>from===n.mod && to==='riverside');
 if(n.active?.length) return n.active.length+' in queue · '+n.active[0].revision?.slice(0,7);
 if(n.mod==='riverside') return linksFor('riverside').length+' pinned inputs';
 if(pin) return 'Pack pin · '+pin[2];
 if(n.mod==='minecraft-toolkit') return linksFor(n.mod).length+' consumers';
 if(n.mod==='minecraft-workspace') return 'Private dashboard · '+((isHosted?siteBuild:n.hosted)||'unknown').slice(0,7);
 return n.branch+' · '+(n.revision?.slice(0,7)||'unknown');
}
function showNode(n){
 const key=n.mod;
 openRecord={kind:'map',mod:key};
 openDetail('Repository map',labelFor(key));
 const check=n.check;
 const release=releaseFor(key);
 const rows=[['Branch',n.branch],['Local revision',n.revision?.slice(0,12)],['Working copy',n.dirty?'Local edits':n.revision?'Clean at snapshot':'Unavailable']];
 if(check){
   rows.push(['Last check',check.state+' · '+check.count+' '+(check.scope==='Project'?'checks':'targets')+(n.dirty?' on committed files':'')],['Recorded',check.at && date(check.at)]);
 }else rows.push(['Last check','No Full queue receipt for this commit']);
 if(n.ci) rows.push(['GitHub CI',n.ci.state+' as of '+date(n.ci.observed*1000)]);
 if(release) rows.push(['Release',release.status+' · '+(release.version||'Version unknown')],['Blocked by',release.blocked.join(', ')],['Pending',release.pending.join(', ')]);
 if(['hammer','builders-workshop','frenchies','florafauna','brine'].includes(key)){
   rows.push(['1.21.1 NeoForge',n.profile==='Matches'?'Profile JAR matches tested bytes':n.profile==='Different'?'Profile JAR differs':'No verified profile match']);
 }
 if(n.promotion){
   const p=n.promotion;
   const [status,,diagnosis]=promotionStatus(p);
   rows.push(...promotionVersions(p),['Riverside promotion',status],
     [p.state==='blocked'?'Blocking failure':'Promotion detail',diagnosis],['Retry after',p.retryAfter&&date(p.retryAfter*1000)]);
 }
 if(key==='minecraft-workspace'){
   rows.push(['Dashboard',deliverySignal(n)[0]],['Hosted UI',isHosted?siteBuild:n.hosted||'Unknown'],
     ['Expected UI',n.expected||'Unknown'],['Audience','Owner only'],['Snapshot',date(data.asOf)]);
 }
 if(key==='riverside') rows.push(['Scope','Offline campaign and pack checks. Pins reflect the committed manifest, not a running instance.']);
 if(key==='wands') rows.push(['Targets','26.1.2 Fabric and NeoForge on playtest']);
 properties(rows);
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
 for(const j of n.active||[]) detail.append(text('p',j.state+' · '+j.scope+' · '+(j.revision||'').slice(0,8)+' · '+date(j.at),'sub'));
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
 const legend=text('div','','netLegend');
 for(const [label,cls] of [['Passed','ok'],['In progress','busy'],['Needs attention','warn'],['Failed','bad'],['Unknown','idle']]){
   const l=text('span',label,cls);legend.append(l);
 }
 root.append(legend);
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
   b.append(title,info,sub);
   b.onclick=()=>showNode(n);
   cards.set(key,b);canvas.append(b);
 }
 function draw(){
   svg.replaceChildren();
   if(!svg.clientWidth) return;
   const area=canvas.getBoundingClientRect();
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
 const tally=graph.nodes.reduce((sum,n)=>sum+(n.active?.length||0),0);
 root.append(text('p',tally+' active queue jobs · '+graph.links.length+' connections · Pack pins come from Riverside’s manifest. Build results and installation checks are separate.','netNote'));
 list.append(root);
 draw();
 if(typeof ResizeObserver!=='undefined'){mapObserver=new ResizeObserver(draw);mapObserver.observe(canvas)}
}
