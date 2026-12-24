'use strict';
const faceSheet=document.querySelector('#faces');
if(faceSheet){if(faceSheet.sheet)faceSheet.media='all';else faceSheet.onload=()=>{faceSheet.media='all'}}
const $=s=>document.querySelector(s),root=$('#root'),dlg=$('#modal');
const h=v=>String(v??'').replace(/[&<>"']/g,a=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[a]));
const icon=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]||''}</svg>`;
const pad=n=>('0'+n).slice(-2), now=()=>new Date(Date.now()+9*3600000).toISOString(), day=(n=0)=>new Date(Date.now()+9*3600000+n*86400000).toISOString().slice(0,10);
const time=(d=0,t='09:00')=>day(d)+'T'+t, fmt=s=>s?s.slice(0,10).replaceAll('-','. '):'미정';
const short=d=>d?d.slice(5,10).replace('-','. '):'미정',delta=d=>d?Math.round((Date.parse(d)-Date.parse(day()))/86400000):99999;
const dateName=()=>`${+day().slice(0,4)}년 ${+day().slice(5,7)}월 ${+day().slice(-2)}일 ${Array.from('일월화수목금토')[new Date(day()).getUTCDay()]}요일`;
const states=['확인 대기','확인 완료','진행 중','검토 대기','마감'], palette=['#225aa1','#008da9','#7562b8','#3d9081','#b27a37','#617693'];
const pages={all:'업무 현황',today:'오늘의 업무',mine:'내 업무',sent:'요청한 업무',review:'검토함',staff:'직원별 업무',projects:'프로젝트별 업무'};
let data=null,viewer=-1,client={session:''};
let page='all',person=0,project=0,group='all',q='',mode='list',sort='default',pf='',af='',sf='',menu='',opened=0,drawer='',mobile=false;

const nativeOn=()=>!!client.popup;
const face=(code,cls='')=>`<span class="tossface ${cls}" aria-hidden="true">${code}</span>`;
const nickname=i=>data.members[i]?.nickname||'';
const personLabel=i=>nickname(i)&&nickname(i)!==data.people[i]?nickname(i)+' ('+data.people[i]+')':data.people[i];
const tablePerson=i=>nickname(i)&&nickname(i)!==data.people[i]?`<span class="aliasPair" title="${name(i)}"><span>${h(nickname(i))}</span><small>${h(data.people[i])}</small></span>`:name(i);
const profileImage=photo=>`<img alt="" src="data:image/png;base64,${h(photo)}">`;
const initial=(i,nick=nickname(i))=>h(Array.from(nick||data.people[i]||'?')[0]);
const av=i=>`<span aria-hidden="true" class="avatar a${i%6}">${data.members[i]?.photo?profileImage(data.members[i].photo):initial(i)}</span>`;
Object.assign(icons,{
 Power:'<path d="M12 2v9M6.2 5.9a9 9 0 1 0 11.6 0"/>',
 Popup:'<rect x="2" y="4" width="20" height="16" rx="3"/><path d="M2 9h20M6 14h6M6 17h9"/>',
 Mail:'<rect x="2" y="4.5" width="20" height="15" rx="3"/><path d="m3 6 8 6a1.7 1.7 0 0 0 2 0l8-6"/>'
});
function statusIcon(key,label,ic,on){
 const state=on?'켜짐':'꺼짐',hint=label+' '+state+' · 설정 열기';
 return `<button class="pcIndicator ${on?'enabled':'disabled'}" type="button" data-act="preferences" data-v="${key}" aria-label="${hint}" title="${hint}">${icon(ic,18)}<span>${label}</span><b>${state}</b></button>`
}
const alertSettingsBtn=()=> (client.mode==='team'?statusIcon('startup','자동 시작','Power',client.startup):'')+statusIcon('popup','팝업 알림','Popup',nativeOn());
// Keep the inbox independent from read receipts and the PC popup preference.
const incomingTasks=()=>data.tasks.filter(t=>t.a===me()&&t.s===0&&(t.r!==me()||t.round>0))
 .sort((a,b)=>b.events.at(-1).at.localeCompare(a.events.at(-1).at));
function mailbox(){
 const count=incomingTasks().length,title=`받은 업무 · 확인 대기 ${count}건`;
 return `<button class="mailbox" type="button" data-act="mailbox" aria-controls="popover" aria-expanded="false" title="${title}" aria-label="${title}">${icon('Mail',22)}${count?`<b>${count>99?'99+':count}</b>`:''}</button>`
}
function inboxPanel(){
 const list=incomingTasks();
 return `<div class="pop alerts inboxPanel"><h3>받은 업무 <span>확인 대기 ${list.length}건</span></h3>
 ${list.map(t=>`<button type="button" data-act="detail" data-v="${t.id}"><div>
 <small>${t.round?'피드백 '+t.round+'회':'새 요청'} · ${name(t.round?t.events.findLast(e=>e.what.endsWith('재요청'))?.who??reviewer(t):t.r)}</small>
 <strong>${h(t.title)}</strong><p>${projectPath(t)} · 마감 ${fmt(t.due)}</p></div>${icon('ChevronRight',16)}</button>`).join('')||'<p>확인을 기다리는 업무가 없습니다.</p>'}
 ${list.length?'<p class="inboxGuide">업무 상세에서 ‘내용 확인 완료’를 누르면 이 목록에서 사라집니다.</p>':''}</div>`
}
function versionNotice(){
 return client.newVersion?`<button type="button" class="versionNotice" data-act="updates">${icon('Download',19)}<div><strong>새 버전 v${h(client.newVersion)}이 있습니다</strong><small>현재 v${h(client.appVersion)} · 업데이트 보기</small></div></button>`:''
}
function prefSwitch(act,label,desc,ic,on,disabled=false){
 return `<div class="settingRow">${icon(ic,20)}<div><strong>${label}</strong><small>${desc}</small></div>
 <button type="button" role="switch" aria-checked="${!!on}" aria-label="${label}" class="settingSwitch" data-act="${act}" ${disabled?'disabled':''}><span>${on?'켜짐':'꺼짐'}</span><i></i></button></div>`
}
function settings(focus=''){
 const team=client.mode==='team';
 show('설정',`<div class="formbody prefs settingsBody">
 <button class="myProfile" data-act="editProfile">${av(me())}<div><strong>${name(me())}</strong><small>닉네임 및 프로필 사진 편집</small></div>${icon('ChevronRight',19)}</button>
 <section><h3>시작 및 알림</h3>
 ${team?prefSwitch('startup','Windows 로그인 시 자동 시작',client.keep?'창을 열지 않고 백그라운드에서 실행합니다.':'다음 로그인 시 ‘이 PC에서 로그인 유지’를 선택해 주세요.','Power',client.startup,!client.keep&&!client.startup):''}
 ${prefSwitch('popup','업무 팝업 알림','새 요청, 피드백, 검토 요청을 이 PC에 표시합니다.','Popup',nativeOn())}
 <div class="prefDetail"><p>팝업을 꺼도 상단 편지에서 미확인 업무를 볼 수 있습니다.</p>${button('preview','팝업 미리보기','Eye','btn')}</div></section>
 <section><h3>업데이트</h3>
 ${team?versionNotice():''}
 <div class="settingRow">${icon('RefreshCcw',19)}<div><strong>현재 버전 v${h(client.appVersion)}</strong><small>${team?'새 버전은 업무 팝업 설정과 별도로 알려 드립니다.':'연습 모드에서는 팀 업데이트를 받지 않습니다.'}</small></div>
 ${team&&!client.newVersion?button('updates','업데이트 확인','','btn'):''}</div></section>
 </div><footer>${button('close','닫기','','btn primary')}</footer>`);
 if(focus==='popup'||focus==='startup')dlg.querySelector('[data-act="'+focus+'"]')?.focus()
}
function profileDialog(){
 const i=me(),m=data.members[i];
 show('내 프로필 편집',`<form data-form="profile" method="post"><div class="formbody profileBody">
 <div class="photoRow"><div class="photoPreview">${av(i)}</div>
 <div><strong>${h(data.people[i])}</strong><div class="photoActions"><input type="file" hidden accept="image/jpeg,image/png,image/webp">
 ${button('pickPhoto','사진 선택','UploadCloud','btn')}${button('removePhoto','사진 삭제','','btn')}</div></div></div>
 <p class="photoHelp">JPG, PNG, WebP · 최대 10MB · 사진 중앙을 정사각형으로 자릅니다.</p>
 ${label('닉네임',input('nickname','비워 두면 등록된 이름을 사용합니다',nickname(i),12,false))}
 <small>최대 12자까지 입력할 수 있습니다. 업무에는 등록된 이름이 함께 표시됩니다.</small>
 ${client.mode==='team'?'<p class="profileNote">닉네임과 축소 사진은 팀원에게 공개됩니다. 변경하거나 삭제해도 이전 값은 팀 변경 기록에 남습니다. 사진 원본은 전송하지 않습니다.</p>':''}
 <p class="error" role="alert"></p></div>
 <footer>${button('preferences','취소','','btn')}<button type="submit" class="btn primary">저장</button></footer></form>`);
 const f=dlg.querySelector('form'),file=f.querySelector('[type=file]'),field=f.elements.nickname,save=f.querySelector('[type=submit]'),preview=f.querySelector('.photoPreview .avatar'),remove=f.querySelector('[data-act=removePhoto]'),error=f.querySelector('.error');
 let change,seq=0;
 f.dataset.profileVersion=String(m.profileVersion||0);
 function refresh(){
  const has=change===undefined?!!m.photo:!!change;
  remove.disabled=!has;
  if(!has)preview.innerHTML=initial(i,field.value.trim());
  save.disabled=change===undefined&&field.value.trim()===(m.nickname||'')
 }
 field.oninput=()=>{error.textContent='';refresh()};
 f.querySelector('[data-act=pickPhoto]').onclick=()=>file.click();
 remove.onclick=()=>{seq++;field.readOnly=false;error.textContent='';change=m.photo?'':undefined;refresh()};
 file.onchange=async()=>{
  const source=file.files[0];file.value='';if(!source)return;
  const turn=++seq;
  error.textContent='';save.disabled=true;field.readOnly=true;
  let bitmap;
  try{
   if(source.size>10*1024*1024||!['image/jpeg','image/png','image/webp'].includes(source.type))throw Error();
   const signature=new Uint8Array(await source.slice(0,12).arrayBuffer());
   if(!(signature[0]===255&&signature[1]===216||signature[0]===137&&signature[1]===80||String.fromCharCode(...signature).match(/^RIFF....WEBP/s)))throw Error();
   bitmap=await createImageBitmap(source,{imageOrientation:'from-image'});
   if(!f.isConnected||turn!==seq)return;
   const side=Math.min(bitmap.width,bitmap.height),canvas=document.createElement('canvas');
   canvas.width=canvas.height=72;
   const ctx=canvas.getContext('2d');ctx.imageSmoothingQuality='high';ctx.fillStyle='white';ctx.fillRect(0,0,72,72);
   ctx.drawImage(bitmap,(bitmap.width-side)/2,(bitmap.height-side)/2,side,side,0,0,72,72);
   const pixels=ctx.getImageData(0,0,72,72).data;
   let rgb='';for(let p=0;p<pixels.length;p+=4)rgb+=String.fromCharCode(pixels[p],pixels[p+1],pixels[p+2]);
   change=btoa(rgb);preview.replaceChildren(canvas)
  }catch{if(turn===seq)error.textContent='사진을 읽지 못했습니다. 10MB 이하의 JPG, PNG, WebP 파일을 선택하세요.'}
  finally{bitmap?.close();if(turn===seq){field.readOnly=false;refresh()}}
 };
 f.profileArgs=()=>({nickname:field.value.trim(),profileVersion:+f.dataset.profileVersion,...(change===undefined?{}:{photo:change})});
 refresh()
}



let incomingTimer,openAfterClose=null;
const incomingEl=$('#incoming');
function hideIncoming(){clearTimeout(incomingTimer);incomingEl.hidden=true;incomingEl.innerHTML=''}
function goIncoming(id){
 if(!allowed(me()))return;
 const t=task(id);hideIncoming();if(!t||![t.a,t.r,reviewer(t)].includes(me()))return toast('업무를 확인할 수 없습니다.');
 if(dlg.open&&dlg.querySelector('form')){openAfterClose=id;return toast('현재 입력을 마치면 도착한 업무가 열립니다.')}
 menu='';pop();detail(t.id)
}
dlg.addEventListener('close',()=>{if(openAfterClose!==null){const next=openAfterClose;openAfterClose=null;goIncoming(next)}});


const me=()=>viewer, name=i=>h(personLabel(i)), proj=i=>h(data.projects[i]), task=id=>data?.tasks.find(t=>t.id===+id);
let timer;function toast(msg){clearTimeout(timer);const n=$('#notice');n.textContent=msg;if(n.showPopover){n.popover='manual';n.showPopover()}n.classList.add('show');timer=setTimeout(()=>{n.classList.remove('show');if(n.hidePopover)n.hidePopover()},2300)}
const active=t=>t.s===2&&t.today===day(),late=t=>t.s<3&&t.due&&delta(t.due)<0;
const applies=(t,g)=>g==='all'||g==='today'&&active(t)||g==='late'&&late(t)||g==='pending'&&t.s<2||g==='doing'&&t.s===2||g==='review'&&t.s===3;
const badge=t=>`<span class="badge s${t.s}"><i></i>${states[t.s]}</span>`;
const tag=t=>t.round?`<span class="tag">${icon('MessageSquareText',13)}피드백 ${t.round}회</span>`:'';
const dot=p=>`<span class="dot" style="--dot:${palette[p%6]}"></span>`;
const opt=(v,label,sel)=>`<option value="${h(v)}" ${String(v)===String(sel)?'selected':''}>${h(label)}</option>`;
const options=(ar,sel)=>(ar===data.projects?projectIds():ar.map((_,i)=>i)).map(i=>opt(i,ar===data.people?personLabel(i):ar[i],sel)).join('');
const select=(field,label,choices,sel,all=false)=>`<div class="select"><select name="${field}" aria-label="${label}">${all?opt('',label,sel):''}${options(choices,sel)}</select>${icon('ChevronDown',15)}</div>`;
const button=(act,label,ic='',cls='',value='')=>`<button type="button" class="${cls}" data-act="${act}" data-v="${h(value)}" title="${h(label)}" aria-label="${h(label)}">${ic?icon(ic,cls.includes('big')?21:18):''}${cls.includes('icononly')?'':`<span>${h(label)}</span>`}</button>`;
const nav=(id,ic,count)=>`<button class="nav ${page===id?'current':''}" ${dragKey((navDefaults.work.includes(id)?'work/':'groups/')+id)} data-act="nav" data-v="${id}" >${icon(ic,20)}${pages[id]}${count?`<em>${count}</em>`:''}</button>`;
const personal=t=>t.r===t.a;
const reviewer=t=>personal(t)?t.reviewer:t.r;
const needsReviewer=t=>personal(t)&&t.s!==4&&!allowed(reviewer(t));
const forReview=t=>t.s===3&&reviewer(t)===me()&&t.a!==me();
const taskCode=t=>t.requestId?`YU-${t.requestId}-${t.part}`:'YU-'+t.id;
const batchTag=t=>t.requestId?`<span class="batchTag">${icon('UsersRound',14)}${t.recipientCount}명 동시 요청</span>`:'';
const selfTag=t=>personal(t)?'<span class="selfTag">본인 업무</span>':'';
function alerts(){
 return data.tasks.filter(t=>t.r===me()||t.a===me()||reviewer(t)===me()).flatMap(t=>t.events.filter(e=>e.who!==me()||(t.a===me()&&e.what==="업무 요청"&&t.r!==me())).map(e=>({...e,id:t.id,title:t.title}))).sort((a,b)=>b.at.localeCompare(a.at)).slice(0,24)
}
let childFilter='all';
const expanded=new Set();
const projectIds=()=>data.projectOrder??data.projects.map((_,i)=>i);
const childrenAt=id=>data.subprojects?.[String(id)]||[];
const childIds=id=>data.childOrders?.[String(id)]??childrenAt(id).flatMap((v,i)=>v==null?[]:[i]);
const projectPath=t=>proj(t.p)+(t.child==null?'':` <span class="branchPath">› ${h(childrenAt(t.p)[t.child])}</span>`);
const belongs=(t,filter)=>filter==='all'||(filter==='none'?t.child==null:t.child===+filter);
let countCache=new Map();
function countTasks(){
 countCache.clear();
 for(const t of data.tasks)if(t.s!==4){
  for(const branch of ['all',t.child??'none']){
   const key=t.p+'/'+branch;countCache.set(key,(countCache.get(key)||0)+1)
  }
 }
}
const openCount=(id,filter)=>countCache.get(id+'/'+filter)||0;
function projectNav(i){
 const labels=childrenAt(i),ids=childIds(i),open=expanded.has(i),title=proj(i);
 const row=(f,n)=>`<button class="subNav ${page==='project'&&project===i&&childFilter===f?'chosen':''}" ${f==='none'?'':dragKey('c/'+i+'/'+f)} data-act="child" data-v="${i}/${f}" title="${h(n)}"><span>${h(n)}</span><small>${openCount(i,f)}</small></button>`;
 return `<div class="treeNode"><div class="treeLine ${page==='project'&&project===i?'chosen':''}">
 <button class="treeToggle" type="button" data-act="expand" data-v="${i}" aria-label="${title} 하위 메뉴 ${open?'접기':'펼치기'}" aria-expanded="${open}">${icon(open?'ChevronDown':'ChevronRight',15)}</button>
 <button class="treeName" ${dragKey('p/'+i)} data-act="project" data-v="${i}" title="${title}">${dot(i)}<span>${title}</span><small>${openCount(i,'all')}</small></button></div>
 ${open?`<div class="treeChildren">${ids.map(j=>row(String(j),labels[j])).join('')}${ids.length&&openCount(i,'none')?row('none','미분류'):''}
 ${button('addChild','하위 메뉴 추가','Plus','addBranch',i)}</div>`:''}</div>`
}
function projectTabs(id,overview=false){
 const ids=childIds(id),labels=childrenAt(id);
 const items=ids.map(i=>[String(i),labels[i]]);
 if(ids.length&&data.tasks.some(t=>t.p===id&&t.child==null))items.push(['none','미분류']);
 const tab=([v,n])=>`<button class="branchTab" data-act="child" data-v="${id}/${v}" aria-pressed="${!overview&&childFilter===v}"><span>${h(n)}</span><b>${openCount(id,v)}</b></button>`;
 const all=['all','전체'];
 const choices=ids.length>6?`<div class="select branchSelect"><select data-parent="${id}" name="branchFilter" aria-label="${proj(id)} 하위 메뉴 선택">
 ${[all,...items].map(([v,n])=>opt(v,(v==='all'?'전체 하위 메뉴':n)+' · '+openCount(id,v)+'건',overview?'all':childFilter)).join('')}</select>${icon('ChevronDown',15)}</div>`:
 (overview?'':tab(all))+items.map(tab).join('');
 return `<div class="branches" aria-label="하위 메뉴">${choices}
 ${button('addChild','하위 메뉴 추가','Plus','addBranch',id)}
 ${overview?'':button('moveOptions','메뉴 이동','ArrowUpDown','addBranch moveLink',id)}
 ${overview?'':`<small>하위 메뉴 ${ids.length}개 · 미마감 건수</small>`}</div>`
}
function childDialog(i){
 show('하위 메뉴 추가',`<form data-form="newProject"><div class="formbody">
 <input type="hidden" name="parent" value="${i}"><div class="context">${proj(i)}</div>
 ${label('하위 메뉴명',input('label','예) 외부용역 프로그램','',30))}
 <p class="hint">현재 하위 메뉴는 ${childIds(i).length}개입니다. 기존 업무의 분류는 그대로 유지됩니다.</p></div>${bar('추가')}</form>`);
 dlg.querySelector('[name=label]').focus()
}
function childInput(id,selected=''){
 const choices=childrenAt(id),ids=childIds(id);
 return !ids.length?'':label('하위 메뉴',`<div class="select"><select name="child" aria-label="하위 메뉴">${opt('','미분류',selected)}${ids.map(i=>opt(i,choices[i],selected)).join('')}</select>${icon('ChevronDown',15)}</div>`)
}
function updateChild(f){
 const id=+f.elements.p.value;
 const el=f.querySelector('.childSlot');
 el.innerHTML=childInput(id,page==='project'&&project===id&&childIds(id).includes(Number(childFilter))?childFilter:'');
 el.hidden=!el.innerHTML
}
const navDefaults={work:['all','today','mine','sent','review'],groups:['projects','staff']};
const navIcons={all:'LayoutDashboard',today:'SunMedium',mine:'UserRound',sent:'Send',review:'Inbox',projects:'Folders',staff:'UsersRound'};
const basicNav=()=>({...navDefaults,...client.navigation});
const dragKey=key=>`draggable="false" data-move-key="${key}"`;
const sourceParts=key=>{
 const [type,ref,child]=key.split('/');
 const local=type==='work'||type==='groups';
 return {type,local,parent:local?ref:+ref,child:child==null?null:+child}
};
function arrangement(key,dst){
 const {type,local,parent,child}=sourceParts(key);
 const other=type==='c'&&parent!==dst;
 const item=child??parent;
 const order=local?basicNav()[type]:type==='p'?projectIds():childIds(dst);
 const title=i=>local?pages[i]:type==='p'?data.projects[i]:childrenAt(dst)[i];
 const siblings=order.filter(i=>other||i!==item);
 return {other,title,siblings,current:other?-1:order.indexOf(item)}
}
function moveOptions(key='',destination,slot){
 const ids=projectIds();
 if(!key)key=page==='project'&&childIds(project).includes(+childFilter)?'c/'+project+'/'+childFilter:'p/'+(page==='project'?project:ids[0]);
 const group=(name,choices)=>`<optgroup label="${h(name)}">${choices.join('')}</optgroup>`;
 const choices=group('프로젝트',ids.map(i=>opt('p/'+i,data.projects[i],key)))+
 ids.filter(i=>childIds(i).length).map(i=>group(data.projects[i]+' 하위 메뉴',childIds(i).map(j=>opt('c/'+i+'/'+j,childrenAt(i)[j],key)))).join('')+
 Object.entries(basicNav()).map(([k,order])=>group(k==='work'?'기본 메뉴 · 이 PC':'업무 모아보기 · 이 PC',order.map(i=>opt(k+'/'+i,pages[i],key)))).join('');
 const field=(name,title,markup)=>label(title,`<div class="select"><select name="${name}" aria-label="${title}">${markup}</select>${icon('ChevronDown',15)}</div>`);
 show('메뉴 이동',`<form data-form="moveMenu"><div class="formbody">
 ${field('source','이동할 메뉴',choices)}<div class="targetSlot"></div><div class="positionSlot"></div>
 <div class="context moveNote" role="status"></div></div>${bar('이동 저장')}</form>`);
 const f=dlg.querySelector('form'),source=f.elements.source,submit=f.querySelector('[type="submit"]');
 f.dataset.menuRev=data.menuRev||0;
 function positions(preferred){
  const {type,local,parent,child}=sourceParts(source.value);
  const dst=type==='c'?+f.elements.target.value:parent;
  const {other,title,siblings,current}=arrangement(source.value,dst);
  const initial=preferred??(other?siblings.length:current);
  const positions=['1 · 맨 위',...siblings.map((i,n)=>(n+2)+' · '+title(i)+' 다음'+(n===siblings.length-1?' (맨 아래)':''))];
  f.querySelector('.positionSlot').innerHTML=field('position','이동할 위치',options(positions,initial));
  const affected=other?data.tasks.filter(t=>t.p===parent&&t.child===child).length:0;
  f.dataset.affected=affected;
  if(!local&&+f.dataset.menuRev!==(data.menuRev||0)){
   submit.disabled=true;
   f.querySelector('.moveNote').textContent='메뉴 구성이 바뀌었습니다. 이동 창을 다시 열어 주세요.';
   return
  }
  const name=type==='c'?childrenAt(parent)[child]:'';
  const collision=other&&(name===data.projects[dst]||siblings.some(i=>title(i).toLowerCase()===name.toLowerCase()));
  const note=f.querySelector('.moveNote');
  const scope=local?'이 PC의 내 계정에만 적용됩니다.':client.mode==='practice'?'연습용 데이터에만 적용됩니다.':'모든 팀원에게 적용됩니다.';
  const trace=type==='c'?data.projects[parent]+' › '+name:'';
  const message=collision?'대상 프로젝트에 같은 이름이 있습니다. 다른 프로젝트를 선택하세요.':
   other?'마감 건을 포함해 업무 '+affected+'건이 함께 이동합니다. 제출·피드백 이력은 그대로 유지됩니다.':
   siblings.length?'이동할 위치를 선택하세요.':type==='c'?'다른 프로젝트를 선택해 이동할 수 있습니다.':'순서를 바꿀 다른 메뉴가 없습니다.';
  note.innerHTML=`${trace?`<strong>${h(trace)}</strong>`:''}<span>${h(message)}</span><small>${scope}</small>`;
  note.classList.toggle('conflict',collision);
  const refresh=()=>{submit.disabled=collision||+f.elements.position.value===current};
  f.elements.position.onchange=refresh;refresh()
 }
 function targets(target,preferred){
  const {type,parent}=sourceParts(source.value);
  f.querySelector('.targetSlot').innerHTML=type==='c'?field('target','대상 프로젝트',options(data.projects,target??parent)):'';
  if(type==='c')f.elements.target.onchange=()=>positions();
  positions(preferred)
 }
 source.onchange=()=>targets();targets(destination,slot);source.focus()
}
async function saveMove(f,values){
 const {type,local,parent,child}=sourceParts(values.source);
 const position=+values.position;
 if(busy||f.querySelector('[type="submit"]').disabled)return;
 if(!local&&+f.dataset.menuRev!==(data.menuRev||0))return toast('메뉴 구성이 바뀌었습니다. 이동 창을 다시 열어 주세요.');
 if(!local)return submitOp('moveMenu',{parent,child:child??'',target:type==='p'?parent:+values.target,position,menuRev:+f.dataset.menuRev,affected:+f.dataset.affected},f);
 busy=true;versionNo++;
 try{
  const navigation=basicNav(),order=navigation[type].filter(i=>i!==parent);
  order.splice(position,0,parent);navigation[type]=order;
  display(await remote('prefs',{navigation}));dlg.close();toast('이 PC에서 사용할 메뉴 순서를 저장했습니다.')
 }catch(e){toast(e.message)}finally{busy=false}
}
let dragged=null;
function clearDrop(){
 root.querySelectorAll('.dropBefore,.dropAfter,.dropIn').forEach(el=>el.classList.remove('dropBefore','dropAfter','dropIn'))
}
function endMoveDrag(){
 clearDrop();dragged=null;root.classList.remove('arranging')
}
root.addEventListener('pointerdown',e=>{
 const row=e.target.closest('[data-move-key]');
 if(!row||busy||e.pointerType==='touch'||e.button!==0||!e.isPrimary)return;
 dragged={row,key:row.dataset.moveKey,rev:data.menuRev||0,id:e.pointerId,x:e.clientX,y:e.clientY,active:false}
});
function menuDrop(e){
 const row=document.elementFromPoint(e.clientX,e.clientY)?.closest('[data-move-key]');
 if(!row||!dragged.row.isConnected||busy||dragged.rev!==(data.menuRev||0))return;
 const key=dragged.key,target=row.dataset.moveKey;
 const from=sourceParts(key),to=sourceParts(target),inside=from.type==='c'&&to.type==='p';
 if(target===key||!inside&&from.type!==to.type)return;
 const after=e.clientY>row.getBoundingClientRect().top+row.offsetHeight/2;
 return {row,key,inside,from,to,after}
}
document.addEventListener('pointermove',e=>{
 if(!dragged||dragged.id!==e.pointerId)return;
 if(!dragged.active){
  if(Math.hypot(e.clientX-dragged.x,e.clientY-dragged.y)<6)return;
  if(!dragged.row.isConnected)return endMoveDrag();
  dragged.active=true;dragged.row.setPointerCapture(e.pointerId);root.classList.add('arranging')
 }
 clearDrop();
 const panel=$('.side-scroll');
 if(!panel)return endMoveDrag();
 const rect=panel.getBoundingClientRect();
 if(e.clientX<rect.right&&e.clientX>rect.left){
  if(e.clientY<rect.top+14)panel.scrollTop-=7;
  else if(e.clientY>rect.bottom-14)panel.scrollTop+=7
 }
 const drop=menuDrop(e);
 if(drop)drop.row.classList.add(drop.inside?'dropIn':drop.after?'dropAfter':'dropBefore')
});
document.addEventListener('pointerup',e=>{
 if(!dragged||dragged.id!==e.pointerId)return;
 const active=dragged.active,drop=active&&menuDrop(e);
 endMoveDrag();
 if(!active)return;
 // Ignore the click generated by releasing the mouse after a drag.
 const cancel=click=>{click.preventDefault();click.stopImmediatePropagation()};
 document.addEventListener('click',cancel,{once:true,capture:true});
 setTimeout(()=>document.removeEventListener('click',cancel,true),0);
 if(!drop)return;
 const {key,from,to,inside,after}=drop;
 const dst=from.type==='c'?to.parent:from.parent;
 const {siblings}=arrangement(key,dst);
 moveOptions(key,dst,inside?siblings.length:siblings.indexOf(to.child??to.parent)+Number(after))
});
document.addEventListener('pointercancel',endMoveDrag);
window.addEventListener('blur',endMoveDrag);

function moveChild(){
 const t=task(opened);
 if(!t||!childIds(t.p).length)return;
 show('하위 메뉴 변경',`<form data-form="classify"><div class="formbody"><div class="context">${proj(t.p)} · ${h(t.title)}</div>${childInput(t.p,t.child??'')}<p class="hint">업무 상태와 제출 이력은 유지됩니다.</p></div>${bar('분류 저장','back')}</form>`)
}
function shell(){
 const order=basicNav();
 const menuButtons=type=>order[type].map(id=>nav(id,navIcons[id],id==='mine'?count:id==='review'?queue:0)).join('');
 const queue=data.tasks.filter(forReview).length;
 const count=data.tasks.filter(t=>t.a===me()&&t.s===0).length;
 return `<div class="layout ${mobile?'overlay':''}">
 <div class="back" data-act="side"></div><aside><button class="brand" data-act="nav" data-v="all">
 <span class="wordMark" aria-hidden="true">YU</span>
 <b>${h(client.appName)}</b><span class="brandSubtitle">${h(client.appSubtitle)}</span></button>
 <div class="side-scroll"><div class="navset">${menuButtons('work')}</div>
 <div class="navset"><h4>업무 모아보기</h4>${menuButtons('groups')}</div>
 <div class="navset projects"><h4>프로젝트 <div class="treeActions">${button('moveOptions','메뉴 이동','ArrowUpDown','sortMenus')}${button('newProject','프로젝트 추가','Plus','icononly')}</div></h4>
 ${projectIds().map(i=>projectNav(i)).join('')}</div></div>
 <div class="sideFoot">${accessMenu()}<div class="footActions">${button('preferences','설정','SlidersHorizontal','help')}${button('help','사용 안내','CircleHelp','help')}</div><div class="demo"><i></i>${client.mode==='team'?'팀 동기화 · Firebase':'연습용 · 이 PC에만 저장'}</div></div></aside>
 <div class="body"><header>${button('side','메뉴','Menu','icononly hamburger')}<label class="search">${icon('Search',20)}<input id="search" type="search" placeholder="${page==='access'?'이름 또는 이메일 검색':'업무명, 프로젝트, 직원 검색'}" aria-label="${page==='access'?'직원 검색':'업무 검색'}" value="${h(q)}"><kbd>/</kbd></label>
 <div class="tools">${alertSettingsBtn()}${mailbox()}<button class="bell" data-act="alerts" aria-expanded="false" aria-controls="popover" aria-label="알림">${icon('Bell',21)}${client.newVersion||alerts().some(e=>e.at>(data.seen[me()]||''))?'<i></i>':''}</button><span class="divider"></span>
 <button class="accountTrigger" data-act="account" aria-expanded="false" aria-controls="popover" aria-label="내 계정">${av(me())}<strong>${h(nickname(me())||data.people[me()])}</strong>${isAdmin()?adminPill():''}${icon('ChevronDown',16)}</button></div><div id="popover"></div></header>
 <main id="main"></main></div></div>`;
}
function reset(){pf=af=sf=q='';group='all';sort='default';menu='';mobile=false;}
function go(to,v,filter='all'){reset();hideIncoming();page=to;if(to==='person')person=+v;if(to==='project'){project=+v;childFilter=filter;expanded.add(project)}render();if(to==='project'&&window.innerWidth>1000)root.querySelector('.subNav.chosen,.treeLine.chosen:only-child')?.scrollIntoView({block:'nearest'});window.scrollTo(0,0)}
function render(){if(!allowed(me()))return;if(page==='access'&&!isAdmin())page='mine';const scroll=$('.side-scroll')?.scrollTop||0;root.innerHTML=shell();$('.side-scroll').scrollTop=scroll;renderMain();pop()}
function pop(){
 let el=$('#popover');if(!el)return;
 for(const item of document.querySelectorAll('header [aria-controls="popover"]'))item.setAttribute('aria-expanded',String(item.dataset.act===menu));
 if(!menu){el.innerHTML='';return}
 if(menu==='mailbox'){el.innerHTML=inboxPanel();return}
 el.innerHTML=`<div class="pop ${menu==='account'?'accountMenu':'alerts'}">${menu==='account'?`<div class="accountInfo"><h3>${name(me())} · ${isAdmin()?'관리자':'직원'}</h3><p>${h(data.members[me()].email)}</p></div>
 ${button('editProfile','내 프로필 편집','UserRound','linebtn')}
 ${button('preferences','설정','SlidersHorizontal','linebtn')}
 ${client.mode==='practice'?`<h3>연습용 계정 전환</h3>${data.people.map((v,i)=>!allowed(i)?'':`<button data-act="switch" data-v="${i}">${av(i)}<span>${h(v)}</span>${i===me()?icon('Check'):''}</button>`).join('')}`:''}
 ${isAdmin()?button('nav','사용 권한 관리','UserRoundCog','linebtn','access'):''}
 ${client.mode==='team'?button('recovery','비밀번호 완전 초기화','RotateCcw','linebtn'):''}
 ${client.mode==='team'?button('updates',client.newVersion?'새 버전 v'+client.newVersion+' 확인':'업데이트 확인','RefreshCcw','linebtn'):''}
 ${client.mode==='team'&&isAdmin()?button('deploy','업데이트 배포','UploadCloud','linebtn'):''}
 ${button('logout',client.mode==='team'?'로그아웃':'연습 종료','UserRound','linebtn')}
 ${button('quit','프로그램 종료','X','linebtn')}`:`<h3>최근 알림</h3>${versionNotice()}<button class="prefsLink" data-act="preferences">${icon("SlidersHorizontal",17)}시작 및 알림 설정</button>${alerts().map(a=>`<button data-act="detail" data-v="${a.id}"><div><strong>${name(a.who)} · ${h(a.what)}</strong><p>${h(a.title)}</p><small>${short(a.at)} ${a.at.slice(11,16)}</small></div></button>`).join('')||'<p>최근 업무 알림이 없습니다.</p>'}`}</div>`
}
function base(){
 return data.tasks.filter(t=>page==='today'?active(t):page==='mine'?t.a===me():page==='sent'?t.r===me():page==='review'?forReview(t):page==='person'?t.a===person:page==='project'?t.p===project&&belongs(t,childFilter):true)
}
function matching(t){
 return (pf===''||+pf===t.p)&&(af===''||+af===t.a)&&(sf===''||+sf===t.s)&&(!q||[t.title,t.body,data.projects[t.p],childrenAt(t.p)[t.child],personLabel(t.r),personLabel(t.a),personLabel(reviewer(t)),t.feedback,taskCode(t)].join(' ').toLowerCase().includes(q.trim().toLowerCase()))
}
function list(){
 const out=base().filter(t=>applies(t,group)&&matching(t));
 if(sort==='due')out.sort((a,b)=>(a.s===4)-(b.s===4)||delta(a.due)-delta(b.due));
 if(sort==='new')out.sort((a,b)=>b.created.localeCompare(a.created)||b.id-a.id);
 if(sort==='update')out.sort((a,b)=>b.events.at(-1).at.localeCompare(a.events.at(-1).at));
 return out
}
function metrics(ts){
 const arr=[['today','오늘 수행 중','☀️'],['pending','시작 전','📨'],['doing','진행 중','⏳'],['review','검토 대기','📋'],['late','기한 초과','⏰']];
 return `<div class="metrics">${arr.map(([id,title,ic],i)=>`<button data-act="metric" class="metric m${i} ${ts.filter(t=>applies(t,id)).length>99?'crowded':''} ${group===id?'selected':''}" data-v="${id}" aria-pressed="${group===id}" title="${i===1?'확인 대기 및 확인 완료':title}"><div><span>${title}</span><b>${ts.filter(t=>applies(t,id)).length}</b><small>건</small></div>${face(ic,'metricFace')}</button>`).join('')}</div>`;
}

function dateCell(t){
 const d=delta(t.due);if(!t.due)return '<span class="muted">미정</span>';
 return `<span class="deadline ${late(t)?'red':d===0&&t.s<3?'blue':''}">${t.due.slice(0,4)===day().slice(0,4)?short(t.due):fmt(t.due)}${late(t)?`<small>${-d}일 초과</small>`:d===0&&t.s<3?'<small>오늘</small>':''}</span>`
}
function sun(t){
 return `<button type="button" data-act="today" data-v="${t.id}" class="sun ${active(t)?'on':''}" title="${active(t)?'오늘 수행 중':'오늘 업무로 표시'}" aria-label="${active(t)?'오늘 업무에서 제외':'오늘 업무로 지정'}" aria-pressed="${active(t)}">${icon('SunMedium',22)}</button>`
}
function row(t){
 return `<tr tabindex="0" data-act="detail" data-v="${t.id}"><td class="subject"><div class="titlecell"><b>${h(t.title)}</b>${batchTag(t)}${selfTag(t)}${tag(t)}</div><div class="sub">${dot(t.p)}<span>${projectPath(t)}</span></div></td><td class="who"><button data-act="person" data-v="${t.a}">${av(t.a)}<span>${tablePerson(t.a)}</span></button></td><td class="requester">${tablePerson(t.r)}${personal(t)?`<small>검토 · ${allowed(reviewer(t))?name(reviewer(t)):t.s===4?'기존 업무':'지정 필요'}</small>`:''}</td><td>${badge(t)}</td><td class="due">${dateCell(t)}</td><td class="suncol">${t.s===2?sun(t):'<span class="muted">–</span>'}</td><td class="chev">${icon('ChevronRight',17)}</td></tr>`
}
function board(ts){
 return `<div class="board">${states.map((st,s)=>`<section>${badge({s})} <b>${ts.filter(t=>t.s===s).length}</b>${ts.filter(t=>t.s===s).map(t=>`<button class="card" data-act="detail" data-v="${t.id}"><span class="sub">${dot(t.p)}<span>${projectPath(t)}</span></span><b>${h(t.title)}</b>${batchTag(t)}${selfTag(t)}${tag(t)}<div>${av(t.a)}${name(t.a)}${active(t)?icon('SunMedium',16):''}${dateCell(t)}</div></button>`).join('')}</section>`).join('')}</div>`
}
function taskArea(ts){
 if(!ts.length)return `<div class="empty">${face("📁")}<b>${q||sf||pf||af||group!=='all'?'조건에 맞는 업무가 없습니다.':page==='review'?'검토할 결과물이 없습니다.':page==='today'?'오늘로 표시한 진행 업무가 없습니다.':'등록된 업무가 없습니다.'}</b>${q||sf||pf||af||group!=='all'?button('clear','필터 초기화','RotateCcw','btn'):button('nav','업무 현황 보기','','btn','all')}</div>`;
 return mode==='list'?`<table><thead><tr><th>업무명 / 프로젝트</th><th>담당자</th><th class="requester">요청자</th><th>진행 상태</th><th class="due"><button data-act="dueSort">예상 마감일 ${icon('ArrowUpDown',14)}</button></th><th class="suncol">오늘</th><th class="chev"></th></tr></thead><tbody>${ts.map(row).join('')}</tbody></table>`:board(ts)
}
function grouped(ts,staff){
 return `<div class="groups">${(staff?data.people.map((_,i)=>i):projectIds()).map(i=>{const label=staff?personLabel(i):data.projects[i];
 const all=ts.filter(t=>staff?t.a===i:t.p===i),tasks=all.filter(t=>t.s!==4).sort((a,b)=>Number(active(b))-Number(active(a))||Number(b.s===2)-Number(a.s===2)||delta(a.due)-delta(b.due));
 if(!all.length&&q)return '';
 return `<article><button class="gtitle" data-act="${staff?'person':'project'}" data-v="${i}">${staff?av(i):dot(i)}<strong>${h(label)}</strong>${staff&&!allowed(i)?'<small>사용 중지</small>':staff&&i===me()?'<small>나</small>':''}${icon('ChevronRight')}</button>
 ${staff?'':projectTabs(i,true)}<div class="totals">오늘 <b>${tasks.filter(active).length}</b>진행 중 <b>${tasks.filter(t=>t.s===2).length}</b>검토 대기 <b>${tasks.filter(t=>t.s===3).length}</b>마감 <b>${all.length-tasks.length}</b></div>
 ${tasks.map(t=>`<button class="gitem" data-act="detail" data-v="${t.id}"><div><b>${active(t)?icon('SunMedium',16):''}${h(t.title)}</b><small>${staff?projectPath(t):name(t.a)}${t.requestId?' · '+t.recipientCount+'명 동시 요청':''} · ${short(t.due)}${t.round?' · 피드백 '+t.round+'회':''}</small></div>${badge(t)}</button>`).join('')||'<div class="blank">미완료 업무가 없습니다.</div>'}</article>`}).join('')||'<div class="empty">검색 결과가 없습니다.</div>'}</div>`
}
function renderMain(){
 if(!allowed(me()))return;if(page==='access')return renderAccess();
 const ts=list(),isGroup=['staff','projects'].includes(page), heading=page==='person'?name(person)+'의 업무':page==='project'?proj(project):pages[page];
 document.title=heading.replace(/&amp;/g,'&')+' · '+client.appName;
 const metric=!isGroup&&!['today','review'].includes(page);
 const sub={today:'담당자가 오늘 수행한다고 표시한 진행 업무입니다.',mine:'내가 담당하는 업무입니다. 직원별 업무에서 동료도 같은 목록을 볼 수 있습니다.',sent:'내가 요청한 업무의 진행 상황과 결과물을 확인하세요.',review:'내가 검토할 결과물입니다. 확인 후 마감하거나 피드백을 보낼 수 있습니다.',person:'직원별 공유 화면입니다. 역할에 따라 담당자, 요청자, 검토자가 업무를 처리할 수 있습니다.',staff:'직원 이름을 누르면 해당 직원의 전체 업무와 마감 내역을 볼 수 있습니다.',projects:'프로젝트를 선택하면 전체 업무와 마감 내역을 볼 수 있습니다.'}[page];
 $('#main').innerHTML=`<div class="head"><div><div class="heading">${page==='person'?av(person):page==='project'?dot(project):''}<h1>${heading}</h1>${['all','today','mine'].includes(page)?`<span class="date">${icon('CalendarDays',16)}${dateName()}</span>`:''}</div>${sub?`<p>${sub}</p>`:''}</div><div class="actions">${page==="all"?button("preview","알림 미리보기","BellRing","btn demoTrigger"):""}${['all','mine','project'].includes(page)?button('selfTask','내 업무 등록','SquarePen','btn selfTask'):''}${isGroup&&(page!=='staff'||isAdmin())?button(page==='staff'?'newStaff':'newProject',page==='staff'?'사용 권한 추가':'프로젝트 추가','Plus','btn minor'):''}${button('new','업무 요청','Plus','btn primary big')}</div></div>
 ${page==='project'?projectTabs(project):''}${metric?metrics(base()):''}
 ${isGroup?grouped(ts,page==='staff'):`<section class="panel"><div class="toolbar">
 <div class="paneltitle"><h2>${({today:'오늘 수행 중',pending:'시작 전',doing:'진행 중',review:'검토 대기',late:'기한 초과'})[group]||'업무 목록'}</h2><b>${ts.length}</b>${group!=='all'||pf||af||sf||q?button('clear','필터 초기화','RotateCcw','icononly reset'):''}</div>
 <div class="filters">${page!=='project'?select('pf','전체 프로젝트',data.projects,pf,true):''}${!['mine','person'].includes(page)?select('af','전체 담당자',data.people,af,true):''}${!['review','today'].includes(page)?select('sf','전체 상태',states,sf,true):''}
 <div class="select sort">${icon('ArrowDownWideNarrow',17)}<select aria-label="정렬" name="sort">${[['default','기본순'],['due','마감일순'],['new','등록일순'],['update','수정일순']].map(([v,x])=>opt(v,x,sort)).join('')}</select>${icon('ChevronDown',15)}</div>
 <div class="switch">${button('mode','목록 보기','List','icononly '+(mode==='list'?'sel':''),'list')}${button('mode','보드 보기','Columns3','icononly '+(mode==='board'?'sel':''),'board')}</div></div></div>
 ${taskArea(ts)}</section>`}`
}
const label=(title,content,cls='')=>`<label class="field ${cls}"><span>${title}</span>${content}</label>`;
const input=(n,ph='',value='',max=100,req=true,type='text')=>`<input type="${type}" name="${n}" value="${h(value)}" maxlength="${max}" placeholder="${h(ph)}" ${req?'required':''}>`;
const area=(n,ph,req=true)=>`<textarea name="${n}" rows="4" maxlength="2500" placeholder="${h(ph)}" ${req?'required':''}></textarea>`;
const bar=(txt,back='close')=>`<footer>${button(back,'취소','','btn')}<button class="btn primary" type="submit">${txt}</button></footer>`;
function show(title,body,cls='form',extra=''){
 dlg.className=cls;dlg.innerHTML=`<div class="dhead"><h2 id="dialogTitle">${title}</h2>${extra}${button('close','닫기','X','icononly big')}</div>${body}`;
 if(!dlg.open)dlg.showModal();dlg.scrollTop=0;signalEditing();
 const f=dlg.querySelector('form');
 if(f){const item=task(opened);if(item)f.dataset.version=item.version;
 if(f.dataset.i!==undefined&&+f.dataset.i>=0)f.dataset.version=data.members[+f.dataset.i].version;}
}

const canSchedule=t=>!!t && t.s<3 && (me()===t.r||me()===t.a);
function scheduleSource(t){
 if(!t.due)return '';
 const event=[...t.events].reverse().find(e=>e.what==='예상 마감일 변경'||e.what==='예상 마감일 지정');
 if(!event)return '';
 const role=event.source||(event.who===t.r?'요청자':'담당자');
 return role+' '+name(event.who)+(event.what.endsWith('변경')?' 변경':' 지정')
}
function duePicker(value='',optional=false){
 const min=value&&value<day()?value:day();
 return `<input name="due" type="date" aria-label="예상 마감일" value="${h(value)}" min="${min}" max="9999-12-31" ${optional?'':'required'}>`
}
function optionalDeadline(){
 return `<div class="dueBlock">${label('예상 마감일 <small>선택</small>',duePicker('',true))}<p>비워 두면 담당자가 업무 시작 전이나 시작할 때 정할 수 있습니다.</p></div>`
}
function dueEvent(e){return e.what==='예상 마감일 변경'||e.what==='예상 마감일 지정'}
function scheduleWho(e){
 const proxy=e.registeredBy!==undefined&&e.registeredBy!==e.who?' · '+name(e.registeredBy)+' 대리 등록':'';
 return (e.source?h(e.source)+' ':'')+name(e.who)+proxy
}

const ownerIndex=0;
const allowed=i=>Number.isInteger(i)&&!!data.people[i]&&(i===ownerIndex||data.members?.[i]?.enabled===true);
const isAdmin=()=>me()===ownerIndex;
let accessFilter='all';
const adminPill=()=>`<span class="ownerPill">${icon('ShieldCheck',14)}관리자</span>`;
function accessMenu(){
 return isAdmin()?`<button type="button" data-act="nav" data-v="access" class="nav manageLink ${page==='access'?'current':''}">${icon('UserRoundCog',20)}사용 권한 관리</button>`:''
}
function personSelector(field,title,id){
 const choices=data.people.map((n,i)=>allowed(i)?opt(i,personLabel(i),id):'').join('');
 return `<div class="select"><select name="${field}" aria-label="${title}" required>${choices}</select>${icon('ChevronDown',15)}</div>`;
}
function actorName(i){return name(i)+(i===ownerIndex?' (관리자)':'')}
function renderAccess(){
 if(!isAdmin())return go('mine');
 document.title='사용 권한 관리 · '+client.appName;
 const activeCount=data.people.filter((_,i)=>allowed(i)).length;
 const rows=data.people.map((n,i)=>{
   const member=data.members[i],active=allowed(i),owner=i===ownerIndex;
   if(accessFilter==='enabled'&&!active||accessFilter==='off'&&active)return '';
   if(q.trim()&&!(personLabel(i)+' '+member.email).toLowerCase().includes(q.trim().toLowerCase()))return '';
   const actions=owner?`<span class="protected">${icon('LockKeyhole',15)}본인 계정</span>`:
     `${button('editMember','수정','Pencil','edit',i)}${button('manageStatus',active?'사용 중지':'사용 재개','',active?'btn suspend small':'btn resume small',i)}`;
   return `<div class="memberRow"><div class="memberMain">${av(i)}<div><b>${h(n)}</b><small>${h(member.email)||(owner?'관리자':'직원')}</small></div></div>
    <div>${owner?adminPill():'직원'}</div><div><span class="badge ${active?'s4':'s0'}"><i></i>${active?'사용 중':'중지됨'}</span></div>
    <small class="since">${member.updated?stamp(member.updated):'최초 등록'}</small><div class="memberActions">${actions}</div></div>`;
 }).join('');
 $('#main').innerHTML=`<div class="head"><div><h1>사용 권한 관리</h1><p>프로그램을 사용할 직원을 추가하고 접근 권한을 관리합니다.</p></div>
 <div class="actions">${button('newStaff','사용 권한 추가','UserRoundPlus','btn primary big')}</div></div>
 <section class="panel accessPanel"><div class="toolbar"><div class="paneltitle"><h2>등록 직원</h2><b>${data.people.length}</b></div>
 <div class="scope">${[['all','전체',data.people.length],['enabled','사용 중',activeCount],['off','중지됨',data.people.length-activeCount]].map(([id,title,num])=>`<button type="button" class="${id===accessFilter?'picked':''}" data-act="accessFilter" data-v="${id}" aria-pressed="${id===accessFilter}">${title} <b>${num}</b></button>`).join('')}</div></div>
 <div class="memberRow memberHead"><span>이름 / 이메일</span><span>권한</span><span>사용 상태</span><span>최근 변경</span><span>관리</span></div>
 ${rows||'<div class="empty">해당하는 직원이 없습니다.</div>'}
 </section>
 <p class="adminInfo">${icon('Info',17)}<span>${client.mode==='practice'?'연습용 직원과 업무는 이 PC에만 저장됩니다.':'직원은 등록한 이메일로 가입하고 인증한 후 로그인할 수 있습니다. 초대 메일은 자동 발송되지 않습니다.'} 폴더 접근 권한은 사내 클라우드에서 별도로 관리합니다.</span></p>
 <section class="panel accessHistory"><div class="toolbar"><h2>권한 변경 이력</h2></div>
 ${data.permissionEvents.length?data.permissionEvents.slice().reverse().map(e=>`<div class="logEntry">${icon('History',17)}<div><strong>${h(e.person)} · ${h(e.action)}</strong><small>${h(e.actor)} · ${stamp(e.at)}</small></div></div>`).join(''):'<p>사용 권한을 추가하거나 변경하면 여기에 기록됩니다.</p>'}
 </section>`
}
function memberDialog(i=-1){
 if(!isAdmin()||i===ownerIndex)return;
 const editing=i!==-1;
 if(editing&&!data.members[i])return;
 const labelText=editing?'직원 정보 수정':'사용 권한 추가';
 show(labelText,`<form data-form="member" data-i="${i}"><div class="formbody">
 ${label('직원 이름',input('personName','직원 이름을 입력하세요',editing?data.people[i]:'',24))}
 ${label('로그인 이메일',editing?`<input type="email" name="email" value="${h(data.members[i].email)}" readonly>`:input('email','staff@example.com','',254,true,'email'))}
 <div class="accessNote"><strong>${icon('UserRoundCheck',18)}직원 권한</strong><p>업무를 요청하고 담당 업무를 처리할 수 있습니다. 사용 권한은 관리자만 변경할 수 있습니다.</p></div>
 <p class="hint">${editing?'이름을 수정해도 담당 업무와 사용 상태가 유지됩니다. 로그인 이메일은 변경할 수 없습니다.':'추가한 직원은 바로 요청자와 담당자 목록에 표시됩니다.'} ${client.mode==='team'?'직원에게 프로그램과 가입할 이메일 주소를 안내하세요.':'이 PC에서만 연습할 수 있습니다.'}</p>
 </div>${bar(editing?'수정 저장':'권한 추가')}</form>`);
 dlg.querySelector('input').focus()
}
function statusDialog(i){
 if(!isAdmin()||i===ownerIndex||!data.members[i])return;
 const on=allowed(i),title=on?'사용 중지':'사용 재개',jobs=data.tasks.filter(t=>t.s<4&&(t.a===i||t.r===i||reviewer(t)===i)).length;
 show(title,`<form data-form="status" data-i="${i}" data-on="${on}"><div class="formbody"><div class="prefHero">${av(i)}<div><strong>${name(i)}</strong><small>${h(data.members[i].email)||'직원'}</small></div></div>
 <p>${on?'사용을 중지하면 이 직원은 새 업무를 받거나 처리할 수 없습니다. 기존 업무와 이력은 그대로 유지됩니다.':'사용을 재개하면 이 직원의 기존 업무와 새 업무 요청 기능이 다시 활성화됩니다.'}</p>
 ${jobs&&on?`<p class="info">${icon('CircleAlert')}현재 이 직원이 요청·담당·검토하는 미마감 업무가 ${jobs}건 있습니다. 처리할 업무가 남아 있다면 중지 전에 확인하세요.</p>`:''}
 </div>${bar(title+' 확인')}</form>`)
}
function reviewerInput(id){
 const eligible=data.people.map((n,i)=>allowed(i)&&i!==id?opt(i,personLabel(i),''):'').join('');
 const prompt=eligible?'검토자를 선택하세요':'선택 가능한 직원이 없습니다';
 return label('검토자 <span class="reqMark">(필수)</span>',`<div class="select"><select name="reviewer" aria-label="검토자" required><option value="" selected disabled>${prompt}</option>${eligible}</select>${icon('ChevronDown',15)}</div>`)
  +`<p class="reviewerHint">${eligible?'선택한 직원에게 결과물을 제출합니다. 해당 직원만 피드백과 최종 마감을 처리할 수 있습니다.':isAdmin()?'사용 권한 관리에서 다른 직원을 추가하거나 사용을 재개해 주세요.':'관리자에게 다른 직원의 사용 권한 등록을 요청하세요.'}</p>`
}
function recipientPicker(selected){
 const ids=data.people.map((_,i)=>i).filter(allowed);
 return `<section class="recipientPicker" role="group" aria-label="담당자 선택">
 <div class="recipientHead"><span>담당자 <b class="recipientCount" aria-live="polite"></b></span>
 <div>${button('selectOthers','요청자 제외 전체','','linkPick')}${button('clearRecipients','선택 해제','','linkPick')}</div></div>
 ${ids.length>6?`<input type="search" class="recipientSearch" placeholder="직원 이름 검색" aria-label="담당자 검색">`:''}
 <div class="recipientList">${ids.map(i=>`<label class="recipientOption">
 <input type="checkbox" name="recipients" value="${i}" ${selected===i?'checked':''} aria-label="${name(i)}">
 <span>${name(i)}</span>${i===me()?'<small>나</small>':''}</label>`).join('')}</div>
 <p class="recipientNone" hidden>일치하는 직원이 없습니다.</p>
 <p class="recipientGuide" aria-live="polite"></p>
 </section>`
}
function selectedPeople(f){
 if(f.elements.a)return [+f.elements.a.value];
 return Array.from(f.querySelectorAll('input[name=recipients]:checked'),el=>+el.value)
}
function filterRecipients(f){
 const q=f.querySelector('.recipientSearch')?.value.trim().toLowerCase()||'';
 const rows=[...f.querySelectorAll('.recipientOption')];
 for(const row of rows)row.hidden=!row.querySelector('span').textContent.toLowerCase().includes(q);
 f.querySelector('.recipientNone').hidden=rows.some(el=>!el.hidden)
}
function pickRecipients(f,others){
 const r=+f.elements.r.value;
 for(const check of f.querySelectorAll('[name=recipients]'))check.checked=others&&+check.value!==r;
 const search=f.querySelector('.recipientSearch');
 if(search)search.value='';
 filterRecipients(f);updateReviewer(f)
}
function updateReviewer(f){
 const ids=selectedPeople(f),count=ids.length,r=+f.elements.r.value,self=ids.includes(r);
 const slot=f.querySelector('.reviewSlot'),picker=f.querySelector('.recipientPicker');
 if(picker){
  picker.querySelector('.recipientCount').textContent=count+'명 선택';
  picker.querySelector('[data-act=clearRecipients]').disabled=!count;
  picker.querySelector('[data-act=selectOthers]').disabled=picker.querySelectorAll('[name=recipients]').length<2;
  picker.querySelector('.recipientGuide').textContent=count>1?
   '담당자별로 업무 '+count+'건을 만듭니다. 진행 상황과 제출 결과는 각각 기록됩니다.':
   count===1?'여러 명을 선택해 한 번에 요청할 수 있습니다.':'한 명 이상 선택하세요. 여러 명을 선택할 수 있습니다.'
 }
 if(!self){slot.replaceChildren();delete slot.dataset.owner}
 else if(slot.dataset.owner!==String(r)){
  slot.dataset.owner=r;
  slot.innerHTML=reviewerInput(r)
 }
 slot.hidden=!self;
 if(self&&count>1)slot.querySelector('.field>span').innerHTML=`${name(r)} 님 본인 업무 검토자 <span class="reqMark">(필수)</span>`;
 else if(self)slot.querySelector('.field>span').innerHTML='검토자 <span class="reqMark">(필수)</span>';
 const submit=f.querySelector('[type=submit]');
 submit.textContent=count>1?count+'명에게 요청':self?'업무 등록':'요청 등록';
 submit.disabled=!count||self&&!data.people.some((_,i)=>i!==r&&allowed(i))
}
dlg.addEventListener('input',e=>{
 if(e.target.matches('.recipientSearch'))filterRecipients(e.target.form)
});
dlg.addEventListener('change',e=>{
 const f=e.target.form;
 if(f?.dataset.form==='new'&&e.target.name==='p')updateChild(f);
 if(f?.dataset.form==='new'&&['recipients','r'].includes(e.target.name))updateReviewer(f)
});
function request(own=false){
 if(!own&&page==='person'&&!allowed(person))return toast('사용이 중지된 직원에게는 업무를 요청할 수 없습니다.');
 const people=own?`<input type="hidden" name="r" value="${me()}"><input type="hidden" name="a" value="${me()}"><div class="selfPerson">${av(me())}<div><small>요청자 · 담당자</small><strong>${name(me())}</strong></div></div>`:
  label('요청자',personSelector('r','요청자',me()))+recipientPicker(page==='person'?person:null);
 show(own?'내 업무 등록':'업무 요청',`<form data-form="new"><div class="formbody">
 ${label('프로젝트',select('p','프로젝트',data.projects,page==='project'?project:pf||0))}<div class="childSlot" hidden></div>
 ${label('업무명',input('title','업무명을 입력하세요','',90))}
 ${people}<div class="reviewSlot" hidden></div>
 ${optionalDeadline()}
 ${label(own?'업무 내용':'요청 내용',area('body','필요한 결과물과 확인해야 할 사항을 적어 주세요.'))}
 ${own?'':`<p class="info">${icon('Info',17)}요청자가 다른 담당자의 결과물을 검토합니다. 대리 등록 시 실제 등록자도 기록됩니다.</p>`}</div>${bar('요청 등록')}</form>`);
 const f=dlg.querySelector('form');
 updateChild(f);updateReviewer(f);f.elements.title.focus()
}
function requestProgress(t){
 if(!t.requestId)return '';
 const parts=data.tasks.filter(v=>v.requestId===t.requestId).sort((x,y)=>x.part-y.part);
 const done=parts.filter(v=>v.s===4).length;
 return `<section class="requestProgress" aria-label="담당자별 진행 현황">
 <div class="progressHead"><strong>담당자별 진행 현황</strong><span>${done} / ${parts.length}명 마감</span></div>
 <div class="progressTrack" aria-hidden="true"><i style="width:${100*done/parts.length}%"></i></div>
 <div class="progressList">${parts.map(v=>`<button type="button" data-act="detail" data-v="${v.id}" aria-current="${t.id===v.id}" aria-label="${name(v.a)} 업무 상세 · ${states[v.s]}" ${t.id===v.id?'disabled':''}>
 <span class="progressPerson">${av(v.a)}<span>${name(v.a)}${v.a===me()?' (나)':''}${v.round?`<small>피드백 ${v.round}회</small>`:''}</span></span>
 <span class="progressDate">${v.s===4?'마감 완료':v.due?short(v.due)+'까지':'기한 미정'}</span>
 ${badge(v)}${icon(t.id===v.id?'Check':'ChevronRight',15)}</button>`).join('')}</div></section>`
}

function replaceReviewer(){
 const t=task(opened);
 if(!t||!needsReviewer(t)||!(t.a===me()||isAdmin()))return;
 show('검토자 지정',`<form data-form="assign"><div class="formbody"><div class="context">${h(t.title)}</div><div class="reviewSlot">${reviewerInput(t.a)}</div></div>${bar('검토자 지정','back')}</form>`);
 if(!data.people.some((_,i)=>i!==t.a&&allowed(i)))dlg.querySelector('[type=submit]').disabled=true
}
function addItem(staff){
 if(staff)return memberDialog();
 show('프로젝트 추가',`<form data-form="newProject"><div class="formbody">${label('프로젝트명',input('label','프로젝트 이름을 입력하세요','',40))}</div>${bar('추가')}</form>`);dlg.querySelector('input').focus()
}
const stamp=d=>fmt(d)+' '+d.slice(11,16);

// Convert the path into an encoded directory URI. No file data is read or posted.
function folderTarget(inputValue){
 const raw=String(inputValue||'').trim().replace(/^"(.+)"$/,'$1').trim();
 if(!raw||/[\u0000-\u001f]/.test(raw))return null;
 if(/^https?:\/\//i.test(raw)){
   try{const url=new URL(raw);if(url.username||url.password||!url.hostname)return null;
     return {path:raw,href:url.href,web:true}
   }catch{return null}
 }
 const v=raw.replaceAll('/','\\');
 const win=v.match(/^([a-z]):\\(.*)$/i),net=v.match(/^\\\\([a-z0-9][a-z0-9._-]*)\\(.+)$/i);
 if(!win&&!net)return null;
 const arr=(win||net)[2].split('\\').filter(Boolean);
 if(net&&(!arr.length||net[1].endsWith('.')||net[1].includes('..')))return null;
 if(arr.some(s=>s==='.'||s==='..'||/[<>:"|?*]/.test(s)||/[ .]$/.test(s)||/^(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?$/i.test(s)))return null;
 if(arr.length&&/\.(exe|msi|lnk|bat|cmd|ps1|vbs|com|url|scr|hta|reg|dll|js|jar|sh|scf|website)$/i.test(arr.at(-1)))return null;
 const head=win?win[1].toUpperCase()+':\\':'\\\\'+net[1]+'\\';
 const start=win?'file:///'+win[1].toUpperCase()+':/':'file://'+net[1]+'/';
 return {path:head+arr.join('\\'),href:start+arr.map(encodeURIComponent).join('/')+(arr.length?'/':''),web:false}
}
function pathInfo(link){
 const f=folderTarget(link);
 if(!f)return `<p class="pathHint">올바른 폴더 주소를 입력해 주세요.</p>`;
 const parts=f.path.split('\\').filter(Boolean);
 return `<div class="folderPreview">${icon('FolderOpen',20)}<div><b>${h(f.web?new URL(f.href).hostname:parts.at(-1))}</b><small>${f.web?'공유 링크':'탐색기 폴더 경로'} · 주소만 저장됩니다.</small></div></div>`
}
function fileList(o){
 const f=folderTarget(o.link);
 return `<article class="output pathResult"><div><b>${o.round+1}차 제출</b><small>${stamp(o.at)}</small></div>
 ${o.memo?`<p class="reportDetails"><b>상세 내용</b>${h(o.memo)}</p>`:''}<small>제출 당시 예상 마감일 · ${fmt(o.due)}</small>
 ${o.link?.trim()?`<div class="folderPath">${icon('FolderOpen',19)}<span>${h(f?f.path:o.link)}</span></div>
 <div class="folderActions">${f?button('folder','폴더 열기','FolderOpen','btn primary',o.round):''}${button('copyPath','경로 복사','Copy','btn',f?f.path:o.link)}</div>
 ${o.sample?'<small>체험용 예시 경로입니다.</small>':''}
 ${!f?.web?'<p class="directoryHelp">폴더가 열리지 않으면 경로를 복사해 Windows 탐색기 주소창에 붙여 넣으세요.</p>':''}
`:''}
 </article>`
}
async function copyPath(path){
 try{await navigator.clipboard.writeText(path);toast('폴더 경로를 복사했습니다.')}
 catch{
  const a=document.createElement('textarea');a.value=path;a.setAttribute('readonly','');a.style.cssText='position:fixed;left:0;top:0;width:2px;height:2px;opacity:0';dlg.append(a);a.select();
  let copied=false;try{copied=document.execCommand('copy')}catch{}a.remove();
  if(!copied){const span=[...dlg.querySelectorAll('.folderPath span')].find(x=>x.textContent===path);if(span){const sel=window.getSelection();sel.removeAllRanges();const range=document.createRange();range.selectNodeContents(span);sel.addRange(range)}}
  toast(copied?'폴더 경로를 복사했습니다.':'경로를 선택했습니다. Ctrl+C로 복사하세요.')
 }
}
dlg.addEventListener('input',e=>{
 if(e.target.form?.dataset.form==='submit')e.target.form.querySelector('.error')?.remove();
 if(e.target.name!=='link'||!$('#folderHint'))return;
 $('#folderHint').innerHTML=e.target.value.trim()?pathInfo(e.target.value):''
});


function actions(t){
 if(t.s===4)return `<div class="done">${icon('CheckCheck')}검토가 끝난 업무입니다.</div>`;
 if(needsReviewer(t)&&(t.a===me()||isAdmin()))return button('replaceReviewer','검토자 지정','UserRoundCheck','btn primary');
 if(forReview(t))return button('feedback','피드백 보내기','MessageSquareText','btn')+button('finish','최종 마감','Check','btn primary');
 if(t.a===me()){
 if(t.s===0)return button('ack','내용 확인 완료','Check','btn primary');
 if(t.s===1)return button('begin','업무 시작','CirclePlay','btn primary');
 if(t.s===2)return button('toggle',active(t)?'오늘 업무에서 제외':'오늘 업무로 지정','SunMedium','btn')+button('submit','결과물 제출','Send','btn primary');
 }
 if(needsReviewer(t))return '<span class="hint">검토자 지정이 필요합니다.</span>';
 const who=t.s===3?reviewer(t):t.a;
 if(!allowed(who))return `<span class="hint">${name(who)} 님의 사용 권한이 중지된 상태입니다.</span>`;
 return `<span class="hint">${name(who)} 님의 ${['내용 확인','업무 시작','결과물 제출','검토'][t.s]} 단계입니다.</span>`
}
function detail(id=opened){
 const t=task(id);if(!t)return;opened=t.id;drawer='detail';
 const events=t.events.slice().reverse();
 const count=events.filter(e=>e.what==='예상 마감일 변경').length;
 show(`업무 상세 <small>${taskCode(t)}</small>`,`<div class="scroll">
 <div class="labels">${badge(t)}${batchTag(t)}${selfTag(t)}${tag(t)}${active(t)?`<span class="todayTag">${icon('SunMedium',16)}오늘 수행 중</span>`:''}</div>
 <h2 class="tasktitle">${h(t.title)}</h2>
 ${requestProgress(t)}
 <div class="steps">${['업무 요청','내용 확인','진행 중','검토 대기','최종 마감'].map((x,i)=>`<div class="${t.s>=i?'passed':''} ${t.s===i?'atstep':''}"><span>${t.s>=i?icon('Check',13):''}</span>${x}</div>`).join('')}</div>
 <div class="requested"><h3>요청 내용</h3><p class="description">${h(t.body)}</p></div>
 <dl><dt>프로젝트</dt><dd>${dot(t.p)}<span>${projectPath(t)}</span>${childIds(t.p).length&&(me()===t.r||me()===t.a||isAdmin())?button('moveChild','하위 메뉴 변경','Pencil','edit'):''}</dd><dt>요청자</dt><dd>${av(t.r)}${name(t.r)}</dd><dt>담당자</dt><dd>${av(t.a)}${name(t.a)}</dd>
 <dt>검토자</dt><dd>${reviewer(t)!=null?`${av(reviewer(t))}<span>${name(reviewer(t))}${!allowed(reviewer(t))?' · 사용 중지':''}</span>`:t.s===4?'기존 마감 업무':'지정 필요'}</dd>
 <dt>예상 마감일</dt><dd class="scheduleCell"><div><strong>${fmt(t.due)}</strong>${canSchedule(t)?button('change',t.due?'수정':'지정','Pencil','edit'):''}${count?button('history','변경 '+count+'회','History','edit'):''}</div><small>${t.due?scheduleSource(t):'요청자 또는 담당자가 지정할 수 있습니다.'}</small></dd>
 ${t.s===4?`<dt>최종 마감일</dt><dd>${stamp((events.find(e=>e.what==='최종 마감')||events[0]).at)}</dd>`:''}</dl>
 ${t.round?`<div class="feedback"><strong>${icon('MessageSquareText',17)}최근 피드백 · ${t.round}회</strong><p>${h(t.feedback)}</p></div>`:''}

 ${t.outputs.length?`<h3>제출한 결과물 <small>${t.outputs.length}건</small></h3>${t.outputs.slice().reverse().map(fileList).join('')}`:''}
 <div class="history"><h3>업무 이력</h3><button data-act="history" class="edit">마감일 이력</button></div>
 <div class="timeline">${events.map(e=>`<div><strong>${h(e.what)}</strong><small>${scheduleWho(e)} · ${stamp(e.at)}</small>${e.detail?`<p>${h(e.detail)}</p>`:''}</div>`).join('')}</div>
 </div><footer>${actions(t)}</footer>`,'drawer')
}
function subform(kind){
 const t=task(opened);let title='',content='',ok='';if(!t)return;
 if(kind==='begin'||kind==='change'){
  const start=kind==='begin';if(!canSchedule(t)||(start&&(t.a!==me()||t.s!==1)))return;
  title=start?'업무 시작':t.due?'예상 마감일 수정':'예상 마감일 지정';
  const previous=t.due?`<p class="existingDue">${scheduleSource(t)} <strong>${fmt(t.due)}</strong></p>`:'';
  const reason=t.due?`<div id="scheduleReason" ${start?'hidden':''}>${label('변경 사유',area('reason','일정을 변경하는 이유를 입력하세요.',!start))}</div>`:'';
  content=previous+label('예상 마감일',duePicker(t.due))+reason+(start?'<label class="check"><input type="checkbox" name="today" checked> 오늘 수행하는 업무로 표시</label>':'');
  ok=start?'진행 시작':t.due?'변경 저장':'마감일 저장';
 }else if(kind==='submit'){
  title='결과물 제출';ok='검토 요청';if(!allowed(reviewer(t)))return toast('검토자 정보를 확인하세요.');
  content=`<p class="reviewTo">검토자 · ${name(reviewer(t))}</p>`+label('상세 내용 <span class="reqMark">(필수)</span>',area('memo','처리 결과를 적어 주세요.\n예) 계약서 검토 의견을 이메일로 보고했습니다.\n예) 사업비 변경 기안문을 작성해 결재를 요청했습니다.'))+
    label('결과물 폴더 주소 <span class="optMark">(선택)</span>',input('link','D:\\Team\\Project\\Result','',1600,false))+
    `<div id="folderHint" aria-live="polite"></div><p class="pathExplain">이메일 보고나 내부 기안은 상세 내용만 작성해도 됩니다. 공유할 폴더가 있으면 탐색기 경로나 공유 링크를 붙여 넣으세요.</p>`;
 }else if(kind==='feedback'){
  title='피드백 보내기';ok='피드백 재요청';
  content=label('수정 요청 내용',area('feedback','보완할 내용과 원하는 결과물을 입력하세요.'))+optionalDeadline()+`<p class="info">${icon('Info',18)}${name(t.a)} 님에게 피드백 ${t.round+1}회로 다시 요청합니다. 이전 결과물과 마감일 이력은 유지됩니다.</p>`
 }else if(kind==='finish'){
  title='최종 마감';ok='마감 확정';content=`<p>제출된 결과물을 검토하셨나요? 마감 후에도 업무 상세에서 결과물과 이력을 볼 수 있습니다.</p>`
 }
 show(title,`<form data-form="${kind}"${kind==='submit'?' novalidate':''}><div class="formbody"><div class="context">${h(t.title)}</div>${content}</div>${bar(ok,'back')}</form>`)
}
dlg.addEventListener('input',ev=>{
 const f=ev.target.form;if(!f||ev.target.name!=='due'||f.dataset.form!=='begin')return;
 const t=task(opened),reason=f.querySelector('#scheduleReason');if(!reason||!t)return;
 const changed=!!ev.target.value&&ev.target.value!==t.due;
 reason.hidden=!changed;f.elements.reason.required=changed;
});
function historyView(){
 const t=task(opened),ev=t.events.filter(e=>e.what.includes('마감일')||e.what.includes('재요청')).reverse();
 show('예상 마감일 이력',`<div class="formbody"><div class="context">${h(t.title)}</div><div class="timeline">${ev.map(e=>`<div><strong>${h(e.what)}</strong><small>${scheduleWho(e)} · ${stamp(e.at)}</small><p>${e.what.includes('재요청')?'새 회차 시작':h(e.detail)}</p></div>`).join('')||'아직 지정한 마감일이 없습니다.'}</div></div><footer>${button('back','상세로 돌아가기','','btn')}</footer>`)
}

function deployForm(){
 if(!isAdmin()||client.mode!=='team')return;
 show('업데이트 배포',`<form data-form="publishRelease"><div class="formbody">
 <div class="context">현재 v${h(client.appVersion)} · 마지막 배포 ${data.release?'v'+h(data.release.version):'없음'}</div>
 <p class="hint">관리자만 쓸 수 있고 직원은 읽기만 가능한 W: 공유 폴더에 팀용 ZIP을 원본 이름으로 올려 주세요.</p>
 ${label('공유 드라이브의 ZIP 경로',input('path','W:\\Updates\\YU_Work_Windows_1.3.1.zip','',700))}
 ${label('배포본 SHA-256 검증값',input('sha256','배포 시 함께 받은 검증값 64자리','',64))}
 <p class="hint">배포 안내에서 받은 검증값을 사용하세요. 파일만 바꾸면 새로 배포되지 않습니다. 배포 후에는 더 높은 버전으로만 갱신할 수 있습니다.</p>
 <label class="check"><input type="checkbox" name="confirm" required>팀 전체에 새 버전 팝업과 자동 설치를 승인합니다.</label>
 </div>${bar('검증 후 배포')}</form>`)
}
async function publishRelease(form,values){
 if(busy||!isAdmin()||values.confirm!=='on')return;
 const btn=form.querySelector('[type=submit]');
 busy=true;versionNo++;btn.disabled=true;btn.textContent='팀 배포본 확인 중…';
 try{
  const packet=await remote('deploy',{path:values.path,sha256:values.sha256,confirmed:true});
  display(packet,true);dlg.close();toast('v'+packet.result.released+' 배포를 등록했습니다.')
 }catch(e){
  let error=form.querySelector('.error');
  if(!error){error=document.createElement('p');error.className='error';form.querySelector('.formbody').append(error)}
  error.textContent=e.message;error.scrollIntoView({block:'nearest'})
 }finally{busy=false;btn.disabled=false;btn.textContent='검증 후 배포'}
}
function help(){
 show('사용 안내',`<div class="formbody helptext">
 <h3>업무 요청과 담당자</h3><p>‘업무 요청’에서 담당자를 여러 명 선택하면 같은 내용이 각자의 내 업무에 등록됩니다. ‘요청자 제외 전체’를 누르면 요청자를 뺀 사용 중인 직원이 모두 선택됩니다. 대리 요청은 등록자도 기록됩니다.</p>
 <h3>동시 요청 확인</h3><p>업무 상세의 ‘담당자별 진행 현황’에서 이름을 선택해 해당 직원의 제출물과 이력을 확인하세요. 마감일 변경, 피드백, 최종 마감은 선택한 직원의 업무에만 적용됩니다. 요청자 본인이 맡는 건에는 다른 검토자가 필요합니다.</p>
 <h3>프로젝트 하위 메뉴</h3><p>왼쪽 화살표로 프로젝트를 펼치거나 프로젝트별 업무에서 하위 메뉴를 추가하세요. 개수 제한은 없습니다. 옆 숫자는 미마감 업무 수입니다. 업무 상세에서 기존 업무도 분류할 수 있습니다.</p>
 <h3>메뉴 이동</h3><p>왼쪽 ‘메뉴 이동’을 누르거나 메뉴를 원하는 곳으로 끌어 놓으세요. 위치와 대상 프로젝트를 확인하고 ‘이동 저장’을 누르면 반영됩니다. 프로젝트와 하위 메뉴 순서는 팀 전체에 공유됩니다. 다른 프로젝트로 옮기면 마감된 업무와 이력도 함께 이동합니다. 기본 메뉴 순서는 이 PC의 내 계정에만 저장됩니다.</p>
 <h3>내 업무 등록과 검토</h3><p>직접 수행하는 업무는 ‘내 업무 등록’에서 본인 외의 검토자를 지정합니다. 검토자는 제출 후 검토함에서 피드백을 보내거나 마감합니다. 기존 검토자가 사용 중지되면 담당자나 관리자가 상세에서 다시 지정합니다.</p>
 <h3>업무 시작과 예상 마감일</h3><p>상세 내용을 읽은 후 담당자가 ‘내용 확인 완료’를 누릅니다. 요청자 또는 담당자가 예상 마감일을 지정할 수 있으며, 업무를 시작할 때까지 정하면 됩니다. 기존 마감일을 바꿀 때는 사유가 필요합니다.</p>
 <h3>제출과 피드백</h3><p>이메일 보고나 내부 기안은 상세 내용만 적어 제출하세요. 폴더가 있으면 탐색기 주소나 공유 링크를 추가할 수 있습니다. 요청자가 피드백을 보내면 확인 대기로 돌아갑니다. 기존 제출 내역은 그대로 남습니다.</p>
 <h3>설정과 받은 업무</h3><p>왼쪽 아래 설정에서 닉네임과 프로필 사진을 바꿀 수 있습니다. 팀 모드에서는 상단 전원과 팝업 아이콘에서 자동 시작과 알림 상태를 확인합니다. 편지 숫자는 내용 확인 전인 새 요청과 피드백 건수입니다. 새 버전은 종 모양 알림함과 설정에서 확인합니다.</p><h3>PC 알림과 프로그램 종료</h3><p>알림으로 업무 상세를 열어도 자동으로 확인되지 않습니다. 업무 창을 닫아도 알림은 작동합니다. 완전히 종료하려면 오른쪽 위 계정 메뉴나 작업 표시줄 아이콘에서 ‘프로그램 종료’를 선택하세요.</p>
 <div class="context">${client.mode==='team'?'팀 모드에서 등록한 정보는 로그인한 직원들과 공유됩니다.':'연습 모드의 업무는 이 PC에만 저장되며 팀으로 전송되지 않습니다.'}</div>
 <p class="credits">${h(client.appName)} · ${h(client.appSubtitle)}<br>Pretendard · Lucide · Tossface</p></div><footer>${button('close','확인','','btn primary')}</footer>`)
}
const viewKey=crypto.randomUUID();
function editing(){return Boolean(dlg.open&&dlg.querySelector('form'))}
function signalEditing(){
 if(data&&client.mode==='team')remote('state',{rev:data.rev,view:viewKey,editing:editing()}).catch(()=>{})
}
dlg.addEventListener('close',signalEditing);

let busy=false, polling=false, versionNo=0, signing=false;
const secret=location.hash.slice(1)||sessionStorage.getItem('yu-secret');
if(location.hash){sessionStorage.setItem('yu-secret',secret);history.replaceState(null,'',location.pathname)}
async function remote(action,fields={}){
 const response=await fetch('/api/'+action,{method:'POST',headers:{'Content-Type':'application/json','X-YU-Token':secret||''},body:JSON.stringify({session:client.session,...fields})});
 const packet=await response.json();
 if(!response.ok)throw Error(packet.error||'처리할 수 없습니다.');
 return packet
}
const msgMap={new:'업무를 요청했습니다.',newProject:'프로젝트를 추가했습니다.',ack:'내용을 확인했습니다.',change:'예상 마감일을 저장했습니다.',begin:'업무를 시작했습니다.',toggle:'오늘의 업무를 변경했습니다.',submit:'검토를 요청했습니다.',feedback:'피드백을 보냈습니다.',finish:'업무를 마감했습니다.',member:'직원 정보를 저장했습니다.',status:'사용 권한을 변경했습니다.'};
function display(packet,explicit=false){
 const changed=packet.session!==client.session;
 const last=client.mode,settingsChanged=packet.mode&&(packet.startup!==client.startup||packet.popup!==client.popup||packet.newVersion!==client.newVersion);
 client=changed?{...packet}:{...client,...packet};
 const warn=$('#statusLine');warn.hidden=!client.warning;warn.textContent=client.warning||'';
 if(!packet.mode){
  if(changed||!last&&!$('#loginForm')){data=null;viewer=-1;openAfterClose=null;if(dlg.open)dlg.close();loginScreen()}
  return
 }
 if(packet.data){
  if(changed){expanded.clear();childFilter='all';openAfterClose=null;if(dlg.open)dlg.close();reset();page='all';opened=0}
  data=packet.data;countTasks();
  if(page==='project'&&childFilter!=='all'&&childFilter!=='none'&&!childIds(project).includes(+childFilter))childFilter='all';
  viewer=data.me;data.seen[viewer]=client.seen||'';
  const search=$('#search'),focused=search===document.activeElement,pos=search?.selectionStart;
  render();
  if(focused&&$('#search')){$('#search').focus();$('#search').setSelectionRange(pos,pos)}
  if(!explicit&&dlg.open&&dlg.classList.contains('drawer')&&task(opened))detail()
 }
 if(settingsChanged&&!changed&&data){if(!packet.data)render();if(dlg.open&&dlg.querySelector('.settingsBody'))settings()}
 if(packet.focus!==undefined){
  if(packet.focus===0){if(!dlg.open)show('알림 미리보기','<div class="formbody">실제 업무 요청이 오면 여기에 요청 내용과 담당자, 예상 마감일이 나타납니다.</div><footer>'+button('close','확인','','btn primary')+'</footer>')}
  else goIncoming(packet.focus);
  remote('focus',{id:packet.focus}).catch(()=>{})
 }
}
async function control(act,v){
 if(busy)return;busy=true;versionNo++;
 try{
  if(act==='preview'){if(dlg.open)dlg.close();await remote('preview')}
  if(act==='popup'||act==='startup'){
   if(act==='startup'&&!client.keep&&!client.startup)return toast('로그아웃 후 로그인 유지를 선택해 주세요.');
   const next=await remote('prefs',{[act]:!client[act]});display(next);settings(act)
  }
  if(act==='preferences'){mobile=false;$('.layout')?.classList.remove('overlay');settings(v)}
  if(act==='updates'){
    const packet=await remote('checkUpdate');display(packet);if(dlg.open&&dlg.querySelector('.settingsBody'))settings();
    toast(packet.newVersion?'새 버전 v'+packet.newVersion+'을 확인했습니다.':'v'+packet.appVersion+' · 현재 배포된 최신 버전입니다.')
  }
  if(act==='folder')await remote('folder',{id:opened,round:+v});
  if(act==='switch'){display(await remote('switch',{employee:+v}));go('mine')}
  if(act==='logout')display(await remote('logout'));
  if(act==='startRecovery'){
   const address=data.members[me()].email;
   display(await remote('logout'));
   loginScreen('recover','',address)
  }
  if(act==='quit'){await remote('quit');document.body.innerHTML=`<div class="loginWrap"><div class="loginBox"><h2>${h(client.appName)} 종료</h2><p>이 창을 닫아 주세요.</p></div></div>`;window.close();signing=true}
 }catch(err){toast(err.message)}
 finally{busy=false}
}
async function submitOp(op,args,form=null,showItem=true){
 if(busy)return;busy=true;versionNo++;
 const submit=form?.querySelector('[type=submit]');if(submit)submit.disabled=true;
 try{
  const packet=await remote('change',{op,args});display(packet,true);
  if(op==='profile'){dlg.close();toast('내 프로필을 저장했습니다.');return}
  if(op==='member'||op==='status'){dlg.close();accessFilter='all';go('access')}
  else if(op==='moveMenu'){dlg.close();go('project',packet.result.parent,packet.result.child==null?'all':String(packet.result.child));toast('메뉴를 이동했습니다.');return}
  else if(op==='newProject'){dlg.close();if(packet.result.parent!=null)go('project',packet.result.parent,String(packet.result.child));else go('projects')}
  else if(showItem){if(op==='new'){if(page!=='project')page='all';reset();render()}detail(packet.result.id)}
  if(op==='new'&&packet.result.ids)return toast(packet.result.ids.length+'명에게 업무를 요청했습니다.');
  toast(op==='newProject'&&args.parent!=null?'하위 메뉴를 추가했습니다.':op==='change'&&args.child!==undefined?'하위 메뉴를 변경했습니다.':op==='change'&&args.reviewer!==undefined?'검토자를 지정했습니다.':op==='new'&&args.reviewer!==undefined?'본인 업무를 등록했습니다.':msgMap[op])
 }catch(e){
  if(form?.isConnected){
    let err=form.querySelector('.error');if(!err){err=document.createElement('p');err.className='error';form.querySelector('.formbody').append(err)}
    err.textContent=e.message;if(op==='submit'&&!args.memo?.trim())form.elements.memo.focus()
  }else toast(e.message)
 }finally{busy=false;if(submit){submit.disabled=false;if(op==='new'&&form.isConnected)updateReviewer(form)}}
}
dlg.addEventListener('submit',ev=>{
 ev.preventDefault();
 const f=ev.target,op=f.dataset.form,args=Object.fromEntries(new FormData(f));
 if(op==='new'){
  const ids=selectedPeople(f);
  if(!ids.length)return toast('담당자를 한 명 이상 선택하세요.');
  delete args.recipients;
  if(ids.length===1)args.a=ids[0];
  else args.assignees=ids
 }
 if(op==='profile'){if(!f.querySelector('[type=submit]').disabled)return submitOp(op,f.profileArgs(),f,false);return}
 if(op==='moveMenu')return saveMove(f,args);
 if(op==='publishRelease')return publishRelease(f,args);
 if(f.dataset.i!==undefined)args.i=+f.dataset.i;
 args.version=Number(f.dataset.version||0);
 args.id=opened;
 if(op==='submit'&&args.link?.trim()&&!folderTarget(args.link))return toast('폴더 주소를 확인하거나 비워 두세요.');
 submitOp(['assign','classify'].includes(op)?'change':op,args,f)
});


document.addEventListener('click',ev=>{
 const b=ev.target.closest('[data-act]'),act=b?.dataset.act,v=b?.dataset.v,t=task(opened);
 if(menu&&!['account','alerts','mailbox'].includes(act)){menu='';pop()}
 if(!data||!b||!allowed(me())||busy)return;
 if((['newStaff','editMember','manageStatus','accessFilter','confirmReset','reset'].includes(act)||act==='nav'&&v==='access')&&!isAdmin())return;
 if(act==='selectOthers'||act==='clearRecipients')return pickRecipients(b.closest('form'),act==='selectOthers');
 if(act==='accessFilter'){accessFilter=v;renderAccess();return}
 if(act==='editMember')return memberDialog(+v);
 if(act==='manageStatus')return statusDialog(+v);
 if(act==='copyPath')return copyPath(v);
 if(act==='deploy')return deployForm();
 if(act==='editProfile')return profileDialog();
 if(act==='updates')return control(act);
 if(act==='recovery'&&client.mode==='team')return show('비밀번호 완전 초기화',`<div class="formbody helptext"><p>로그아웃하고 이 PC의 로그인 유지 정보를 지웁니다. 다음 화면에서 가입 이메일로 초기화 메일을 요청할 수 있습니다.</p><div class="context">${h(data.members[me()].email)}</div><p>업무와 사용 권한은 그대로 유지됩니다.</p></div><footer>${button('close','취소','','btn')}${button('startRecovery','로그아웃 후 계속','','btn primary')}</footer>`);
 if(['preview','preferences','popup','startup','logout','startRecovery','quit','folder','switch'].includes(act))return control(act,v);
 if(act==='expand'){
   const node=b.closest('.treeNode'),id=+v;
   if(expanded.has(id))expanded.delete(id);else expanded.add(id);
   node.outerHTML=projectNav(id);return
 }
 if(act==='child'){const [id,filter]=v.split('/');return go('project',id,filter)}
 if(act==='moveOptions')return moveOptions();
 if(act==='addChild')return childDialog(+v);
 if(act==='moveChild')return moveChild();
 if(act==='nav')return go(v);
 if(act==='side'){mobile=!mobile;$('.layout').classList.toggle('overlay',mobile);return}
 if(['person','project'].includes(act))return go(act,v);
 if(act==='new'||act==='selfTask'){hideIncoming();return request(act==='selfTask')}
 if(act==='replaceReviewer')return replaceReviewer();
 if(act==='detail'){hideIncoming();return detail(v)}
 if(act==='newStaff'||act==='newProject')return addItem(act==='newStaff');
 if(act==='help')return help();
 if(act==='account'||act==='alerts'||act==='mailbox'){
 menu=menu===act?'':act;if(act==='alerts'){data.seen[me()]=now();remote('read',{at:data.seen[me()]}).catch(()=>{});if(!client.newVersion)$('.bell i')?.remove()}pop();return
 }
 if(act==='close')return dlg.close();
 if(act==='back')return detail();
 if(act==='history')return historyView();

 if(act==='today'||act==='toggle'||act==='ack'){
 const current=act==='today'?task(v):t;
 if(!current||current.a!==me())return toast('해당 담당자만 처리할 수 있습니다.');
 return submitOp(act==='ack'?'ack':'toggle',{id:current.id,version:current.version},null,act!=='today')
 }
 if(['begin','change','submit','feedback','finish'].includes(act))return subform(act);
 if(act==='metric'){group=group===v?'all':v;sf=''}
 if(act==='clear'){reset();$('#search').value=''}
 if(act==='mode')mode=v;
 if(act==='dueSort')sort=sort==='due'?'default':'due';
 renderMain()
});
root.addEventListener('input',e=>{if(e.target.id==='search'){q=e.target.value;renderMain()}});
root.addEventListener('change',e=>{const {name:n,value:v}=e.target;if(n==='branchFilter')return go('project',+e.target.dataset.parent,v);if(n==='pf')pf=v;if(n==='af')af=v;if(n==='sf'){sf=v;group='all'}if(n==='sort')sort=v;renderMain()});
document.addEventListener('keydown',e=>{
 if(!data||dlg.open||!allowed(me()))return;
 if(e.key==='Escape'){menu='';pop();if(mobile){mobile=false;$('.layout').classList.remove('overlay')}}
 if(e.key==='/'&&!/INPUT|TEXTAREA/.test(e.target.tagName)){e.preventDefault();$('#search').focus()}
 if((e.key==='Enter'||e.key===' ')&&e.target.matches('tr')){e.preventDefault();detail(e.target.dataset.v)}
});
dlg.addEventListener('click',e=>{if(e.target===dlg&&e.clientX<dlg.getBoundingClientRect().left)dlg.close()});
let currentDay=day();setInterval(()=>{if(data&&currentDay!==day()){currentDay=day();render();if(dlg.open&&dlg.classList.contains('drawer'))detail()}},30000);

function loginScreen(mode='login',notice='',address=''){
 const titles={login:'팀 로그인',signup:'첫 가입',recover:'비밀번호 완전 초기화',sent:'메일함을 확인해 주세요',verify:'인증 메일 재발송'};
 const copy={
  login:'가입한 이메일과 '+h(client.appName)+' 전용 비밀번호를 입력하세요.',
  signup:'관리자가 등록한 이메일과 새 비밀번호를 입력하세요. 가입 후 메일 인증이 필요합니다.',
  verify:'가입할 때 사용한 이메일과 '+h(client.appName)+' 비밀번호로 인증 메일을 다시 받을 수 있습니다.',
  recover:'이전 비밀번호 없이 가입한 메일에서 새 비밀번호를 설정할 수 있습니다.',
  sent:'가입된 주소라면 아래 메일함으로 비밀번호 재설정 링크가 도착합니다.'
 };
 const buttons={login:'로그인',signup:'가입하고 인증 메일 받기',recover:'초기화 메일 받기',verify:'인증 메일 받기'};
 const sent=mode==='sent',recovery=mode==='recover'||sent;
 document.title=titles[mode]+' · '+client.appName;
 root.innerHTML=`<main class="loginWrap"><section class="loginBox"><div class="loginBrand"><span class="wordMark" aria-hidden="true">YU</span><div><strong>${h(client.appName)}</strong><small>${h(client.appSubtitle)}</small></div></div>
 <h1>${titles[mode]}</h1>
 <p>${client.configured?copy[mode]:'팀 연결 파일이 없습니다. 관리자에게 팀용 프로그램을 요청하세요.'}</p>
 <form id="loginForm" method="post">
 ${client.configured?(sent?`<div class="resetSteps"><bdi>${h(address)}</bdi>
   <ol><li>최근에 받은 메일의 링크를 여세요.</li><li>열린 페이지에서 새 비밀번호를 저장하세요.</li><li>이 창으로 돌아와 다시 로그인하세요.</li></ol>
   <small>메일이 없으면 스팸함과 가입 주소를 확인하세요. 링크가 만료됐다면 메일을 다시 요청하세요.</small></div>
   <p class="formMsg" role="status" hidden></p>
   <button type="button" class="btn primary big" data-login="updated">새 비밀번호로 로그인</button>`:`
   ${label('이메일',`<input name="email" type="email" required maxlength="254" autocomplete="username" value="${h(address)}" placeholder="name@example.com">`)}
   ${recovery?'<div class="resetSteps">메일을 요청하면 이 PC의 로그인 유지 정보만 지웁니다. 메일에서 새 비밀번호를 저장할 때까지 기존 비밀번호로 로그인할 수 있습니다.<small>직원 권한과 업무 기록은 그대로 유지됩니다.</small></div>':label('비밀번호',`<input name="password" type="password" required autocomplete="${mode==='signup'?'new-password':'current-password'}" maxlength="256" ${mode==='signup'?'minlength="10"':''} placeholder="${mode==='signup'?'10자 이상 입력하세요':'비밀번호를 입력하세요'}">`)}
   ${mode==='login'?'<label class="check"><input type="checkbox" name="keep">이 PC에서 로그인 유지</label>':''}
   <p class="formMsg" role="status" hidden></p>
   <button type="submit" class="btn primary big">${buttons[mode]}</button>`):''}
 </form>
 ${mode==='login'&&client.configured?'<button class="recoverLink" data-login="recover">비밀번호 완전 초기화</button>':''}
 <div class="loginLinks">${client.configured?(mode==='login'?['signup','verify']:['login']).map(k=>`<button data-login="${k}">${k==='login'?'로그인으로 돌아가기':titles[k]}</button>`).join(''):''}
 ${sent?'<button data-login="resend">메일 재발송</button><button data-login="recover">주소 수정</button>':''}
 ${mode==='login'&&client.savedLogin?'<button data-login="forget">이 PC의 로그인 정보 지우기</button>':''}</div>
 ${mode==='login'?`<div class="localOption"><button class="btn" data-login="practice">${icon('Monitor',18)}이 PC에서 연습하기</button><small>연습 데이터는 팀 업무와 분리됩니다.</small></div>`:''}
 <div class="loginFoot"><small>v${h(client.appVersion)}</small><button class="exitLogin" data-login="quit">프로그램 종료</button></div></section></main>`;
 const form=$('#loginForm'),msg=form.querySelector('.formMsg');
 function message(content,ok){
  if(!msg)return toast(content);
  msg.textContent=content;msg.classList.toggle('good',ok);msg.hidden=false
 }
 if(notice)message(notice,true);
 if(sent){
  const btn=root.querySelector('[data-login=resend]'),until=Date.now()+60000;
  const tick=()=>{
   if(!btn.isConnected)return;
   const seconds=Math.ceil((until-Date.now())/1000);
   btn.disabled=seconds>0;
   btn.textContent=seconds>0?`${seconds}초 후 재발송`:'메일 재발송';
   if(seconds>0)setTimeout(tick,1000)
  };tick()
 }
 async function enter(method){
   if(busy)return;busy=signing=true;versionNo++;
   const values=Object.fromEntries(new FormData(form));
   const target=(values.email??address).trim();
   const submit=form.querySelector('[type=submit]');
   if(submit){submit.disabled=true;submit.textContent=method==='recover'?'메일 요청 중…':'확인 중…'}
   try{
    if(method==='forget'){
     display(await remote('forget'));loginScreen('login','이 PC에 저장된 로그인 정보를 지웠습니다.',target);return
    }
    const fields={method};
    if(method!=='practice')fields.email=target;
    if(['login','verify','signup'].includes(method))fields.password=values.password;
    if(method==='login')fields.keep=!!values.keep;
    const packet=await remote('login',fields);
    if(method==='recover'){
      display(packet);loginScreen('sent','',target)
    }else if(packet.notice)loginScreen('login',packet.notice,target);
    else display(packet)
   }catch(e){
     message(e instanceof TypeError?'프로그램에 연결할 수 없습니다. 앱을 다시 열어 주세요.':e.message,false)
   }finally{
    busy=signing=false;
    if(submit){submit.disabled=false;submit.textContent=buttons[mode]}
   }
 }
 form.onsubmit=e=>{e.preventDefault();if(!sent)enter(mode)};
 root.querySelectorAll('[data-login]').forEach(el=>el.onclick=()=>{
  if(busy)return;
  const k=el.dataset.login;
  if(k==='quit')return control(k);
  if(k==='practice'||k==='forget')return enter(k);
  if(k==='resend')return enter('recover');
  const target=form.elements.email?.value??address;
  if(k==='updated'){
    loginScreen('login','메일에서 저장한 새 비밀번호를 입력하세요.',target);
    $('#loginForm').elements.password.focus();return
  }
  loginScreen(k,'',target)
 })
}

async function poll(){
 if(polling||busy||signing)return;
 const last=versionNo;polling=true;
 try{
   const packet=await remote('state',{rev:data?.rev,view:viewKey,editing:editing()});
   if(packet.restarting){signing=true;document.body.innerHTML='<main class="loginWrap"><section class="loginBox"><h2>새 버전으로 다시 시작합니다.</h2><p>새 창이 열리면 이 창을 닫아 주세요.</p></section></main>';window.close();return}
   if(last===versionNo)display(packet)
 }
 catch(error){const n=$('#statusLine');if(n){n.hidden=false;n.textContent='프로그램 연결이 끊어졌습니다. 앱을 다시 열어 주세요.'}}
 finally{polling=false}
}
poll();setInterval(poll,1300);



