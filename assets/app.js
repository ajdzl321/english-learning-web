'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const dbName = 'english-learning-web-private-key-v1';
  const storeName = 'credentials';
  let pack = null, lessons = [], currentKey = null, selectedId = '', activeTab='sentences', practiceQueue=[], practiceIndex=0, mistakes={}, navExpanded=false;
  const navPreviewCount=3;
  const tabs = [['sentences','문장 비교'],['vocab','핵심 표현 10'],['expansion','응용 12문장'],['quiz','복습 퀴즈']];
  const enc = new TextEncoder();
  const escapeHTML = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const b64bytes = s => Uint8Array.from(atob(s), c => c.charCodeAt(0));
  const safeStatus = (t) => $('lockStatus').textContent=t;
  function openDb(){return new Promise((resolve,reject)=>{const req=indexedDB.open(dbName,1);req.onupgradeneeded=()=>req.result.createObjectStore(storeName);req.onsuccess=()=>resolve(req.result);req.onerror=()=>reject(req.error);});}
  async function dbRead(){try{const db=await openDb();return await new Promise((ok,fail)=>{const tx=db.transaction(storeName,'readonly');const r=tx.objectStore(storeName).get('reader');r.onsuccess=()=>{db.close();ok(r.result||null)};r.onerror=()=>{db.close();fail(r.error)};});}catch{return null;}}
  async function dbWrite(key){try{const db=await openDb();await new Promise((ok,fail)=>{const tx=db.transaction(storeName,'readwrite');tx.objectStore(storeName).put(key,'reader');tx.oncomplete=ok;tx.onerror=()=>fail(tx.error)});db.close();return true;}catch{return false;}}
  async function dbClear(){try{const db=await openDb();await new Promise((ok,fail)=>{const tx=db.transaction(storeName,'readwrite');tx.objectStore(storeName).delete('reader');tx.oncomplete=ok;tx.onerror=()=>fail(tx.error)});db.close();}catch{}}
  async function readPem(file){const raw=await file.text();if(!raw.includes('BEGIN PRIVATE KEY'))throw Error('PKCS#8 개인 키(.pem) 파일이 아닙니다.');const b64=raw.replace(/-----BEGIN PRIVATE KEY-----|-----END PRIVATE KEY-----|\s/g,'');return crypto.subtle.importKey('pkcs8',b64bytes(b64),{name:'RSA-OAEP',hash:'SHA-256'},false,['decrypt']);}
  async function getPack(){const res=await fetch(`data/lessons.enc.json?v=${Date.now()}`,{cache:'no-store'});if(!res.ok)throw Error('데이터 요청 실패 ('+res.status+')');const obj=await res.json();if(obj.format!=='ELW1'||!obj.wrappedKey||!obj.iv||!obj.ciphertext)throw Error('암호화 데이터 형식이 맞지 않습니다.');return obj;}
  async function decryptDataset(box,key){
    const aesRaw=await crypto.subtle.decrypt({name:'RSA-OAEP'},key,b64bytes(box.wrappedKey));
    const aesKey=await crypto.subtle.importKey('raw',aesRaw,{name:'AES-GCM'},false,['decrypt']);
    const unsealed=await crypto.subtle.decrypt({name:'AES-GCM',iv:b64bytes(box.iv)},aesKey,b64bytes(box.ciphertext));
    if(typeof DecompressionStream==='undefined')throw Error('브라우저가 압축 해제를 지원하지 않습니다. 최신 Chrome을 이용해 주세요.');
    const ungzip=new Blob([unsealed]).stream().pipeThrough(new DecompressionStream('gzip'));
    const raw=await new Response(ungzip).text();const result=JSON.parse(raw);
    if(result.schema!==1||!Array.isArray(result.lessons)||!result.lessons.every(x=>x.id&&x.date&&x.tabs))throw Error('학습 데이터 검증 실패');
    return result;
  }
  // Incremental encrypted additions avoid ever needing the private recovery key
  // during a future publication. The public manifest contains opaque paths only.
  async function decryptCollection(initial,key){
    const base=await decryptDataset(initial,key);
    const response=await fetch(`data/additions.json?v=${Date.now()}`,{cache:'no-store'});
    if(!response.ok)throw Error('추가 학습 목록을 읽지 못했습니다. ('+response.status+')');
    const manifest=await response.json();
    const paths=manifest.records;
    if(manifest.format!=='ELW1-additions'||manifest.schema!==1||!Array.isArray(paths)||paths.length>2000||new Set(paths).size!==paths.length||!paths.every(p=>typeof p==='string'&&/^data\/records\/[a-f0-9]{32}\.enc\.json$/.test(p)))throw Error('학습 목록 검증 실패');
    const all=base.lessons.slice(),ids=new Set(all.map(l=>l.id));
    // Always validate every encrypted record before making any data visible.
    for(const path of paths){
      const res=await fetch(path+`?v=${Date.now()}`,{cache:'no-store'});
      if(!res.ok)throw Error('추가 학습 데이터 요청 실패 ('+res.status+')');
      const one=await decryptDataset(await res.json(),key);
      if(one.lessons.length!==1||one.counts.lessons!==1||one.counts.expressions!==10||one.counts.expansion!==12||one.counts.quiz!==4||one.counts.writing!==1)throw Error('추가 학습 데이터 수량 오류');
      const lesson=one.lessons[0];
      if(ids.has(lesson.id))throw Error('동일 학습 ID 중복');
      ids.add(lesson.id);all.push(lesson);
    }
    all.sort((a,b)=>(a.date===b.date?b.id.localeCompare(a.id):b.date.localeCompare(a.date)));
    const countCards=t=>all.reduce((n,l)=>n+l.cards.filter(c=>c.type===t).length,0);
    return {lessons:all,counts:{lessons:all.length,expressions:base.counts.expressions+paths.length*10,expansion:countCards('expansion'),quiz:countCards('quiz'),writing:countCards('writing')}};
  }
  async function unlockWith(key,persist){
    const data=await decryptCollection(pack,key);currentKey=key;lessons=data.lessons;
    if(persist){const ok=await dbWrite(key);if(!ok)safeStatus('현재 브라우저에서는 키 저장이 제한되어 있어 새로고침 후 다시 불러와야 할 수 있습니다.');}
    $('locked').hidden=true;$('content').hidden=false;$('stats').hidden=false;
    $('s-lessons').textContent=data.counts.lessons;$('s-vocab').textContent=data.counts.expressions;$('s-exp').textContent=data.counts.expansion;$('s-quiz').textContent=data.counts.quiz;
    $('lastDate').textContent='최신 학습: '+lessons[0]?.date;
    try{mistakes=JSON.parse(localStorage.getItem('english-web-wrong-v1')||'{}')||{}}catch{mistakes={}}
    selectedId=lessons.some(x=>x.id===selectedId)?selectedId:lessons[0]?.id||'';updateDates();render();
  }
  async function refresh(){
    $('refresh').disabled=true;$('updateStatus').textContent='';
    try{
      const incoming=await getPack();pack=incoming;
      if(!currentKey)currentKey=await dbRead();
      if(currentKey){
        try{
          await unlockWith(currentKey,false);
          $('updateStatus').textContent='최신 기록 확인 완료';
        }catch(err){
          if(lessons.length){
            $('updateStatus').textContent='최신 기록 동기화 실패 · 이전 기록을 유지합니다. ('+String(err.message||'오류')+')';
          }else{
            currentKey=null;$('content').hidden=true;$('stats').hidden=true;$('locked').hidden=false;
            safeStatus('학습 데이터를 열 수 없습니다. 복호화 키와 데이터 상태를 확인하세요.');
          }
        }
      }else safeStatus('암호화 기록이 준비되었습니다. 개인 키 파일을 선택하세요.');
    }catch(e){
      if(lessons.length){
        $('updateStatus').textContent='최신 기록 확인 실패 · 이전 기록을 유지합니다. ('+String(e.message||'오류')+')';
      }else safeStatus(String(e.message||'데이터 요청 실패'));
    }
    finally{$('refresh').disabled=false;}
  }
  const selected=()=>lessons.find(x=>x.id===selectedId);
  function matches(){const search=$('search').value.trim().toLowerCase(),date=$('date').value;return lessons.filter(l=>(!date||l.date.startsWith(date))&&(!search||[l.date,l.title,...Object.values(l.tabs)].join(' ').toLowerCase().includes(search)));}
  function updateDates(){const yearMonths=new Set(lessons.map(l=>l.date.slice(0,7)));const dates=[...new Set(lessons.map(l=>l.date))];$('date').replaceChildren();const option=(val,label)=>{const o=document.createElement('option');o.value=val;o.textContent=label;$('date').append(o)};option('','전체 기록');[...yearMonths].sort().reverse().forEach(x=>option(x,x+' 월별'));dates.sort().reverse().forEach(x=>option(x,x));}
  function renderNav(list){
    const canExpand=list.length>navPreviewCount;
    if(!canExpand)navExpanded=false;
    let visible=navExpanded?list:list.slice(0,navPreviewCount);
    // Keep an older selected lesson reachable when collapsing the list.
    if(!navExpanded&&canExpand&&!visible.some(l=>l.id===selectedId)){
      const selectedEntry=list.find(l=>l.id===selectedId);
      if(selectedEntry)visible=[...list.slice(0,navPreviewCount-1),selectedEntry];
    }
    const count=$('recordCount'),nav=$('lessonNav'),toggle=$('lessonNavToggle');
    count.textContent=`${visible.length} / ${list.length}건 표시`;
    nav.dataset.expanded=String(navExpanded);
    toggle.hidden=!canExpand;
    toggle.setAttribute('aria-expanded',String(navExpanded));
    toggle.textContent=navExpanded?'목록 접기':`전체 ${list.length}건 펼치기`;
    nav.replaceChildren();
    for(const l of visible){const b=document.createElement('button');b.className='lesson-btn';b.type='button';b.dataset.id=l.id;b.setAttribute('aria-pressed',String(l.id===selectedId));const date=document.createElement('span');date.className='lesson-date';date.textContent=l.date;const title=document.createElement('span');title.className='lesson-name';title.textContent=l.title;b.append(date,title);nav.append(b);}
    if(!navExpanded)nav.scrollTop=0;
  }
  function render(){const list=matches();if(!list.some(x=>x.id===selectedId))selectedId=list[0]?.id||'';
    renderNav(list);
    const lesson=selected();if(!lesson){$('detail').innerHTML='<div class="empty">검색 결과가 없습니다.</div>';return;}
    const docLink=(typeof lesson.doc==='string' && lesson.doc.startsWith('https://docs.google.com/'))?`<a href="${escapeHTML(lesson.doc)}" target="_blank" rel="noopener noreferrer">Google Docs 원본 ↗</a>`:'';
    $('detail').innerHTML=`<div class="detail-header"><div><span class="lesson-date">${escapeHTML(lesson.date)}</span><h2>${escapeHTML(lesson.title)}</h2></div>${docLink}</div><div class="tabs" role="tablist">${tabs.map(([key,label])=>`<button type="button" class="tab ${activeTab===key?'active':''}" data-tab="${key}" aria-selected="${activeTab===key}">${label}</button>`).join('')}</div><div class="lesson-body">${lesson.tabs[activeTab]||''}</div>`;
  }
  function play(t){if(!('speechSynthesis' in window)){alert('이 브라우저는 문장 듣기를 지원하지 않습니다.');return;}speechSynthesis.cancel();const u=new SpeechSynthesisUtterance(t.replace(/\s*\/\s*/g,', '));u.lang='en-US';u.rate=Number($('rate').value)||1;speechSynthesis.speak(u);}
  function cards(){const scope=$('practiceScope').value==='selected'?lessons.filter(x=>x.id===selectedId):lessons;const mode=$('practiceMode').value;if(mode==='wrong')return scope.flatMap(x=>x.cards).filter(x=>mistakes[x.id]);return scope.flatMap(x=>x.cards).filter(x=>x.type===mode);}
  function renderPractice(){const card=practiceQueue[practiceIndex];if(!card){$('practiceCard').hidden=true;$('practiceStatus').textContent='학습할 문장이 없습니다. 범위나 유형을 바꿔 보세요.';return;}
    $('practiceStatus').textContent='';$('practiceCard').hidden=false;$('pPosition').textContent=`${practiceIndex+1} / ${practiceQueue.length}`;$('pQuestion').textContent=card.q;$('pDraft').value='';$('pAnswer').textContent=card.a;$('pExtra').textContent=card.extra||'';$('pExtra').hidden=!card.extra;$('pAnswerBox').hidden=true;
  }
  function nextCard(){practiceIndex++;renderPractice();}
  function grade(wrong){const card=practiceQueue[practiceIndex];if(!card)return;if(wrong)mistakes[card.id]=true;else delete mistakes[card.id];try{localStorage.setItem('english-web-wrong-v1',JSON.stringify(mistakes))}catch{}nextCard();}
  $('lessonNav').addEventListener('click',e=>{const b=e.target.closest('.lesson-btn');if(!b)return;selectedId=b.dataset.id;activeTab='sentences';render();if(window.innerWidth<801)$('detail').scrollIntoView({behavior:'smooth',block:'start'});});
  $('detail').addEventListener('click',e=>{const tab=e.target.closest('[data-tab]');if(tab){activeTab=tab.dataset.tab;render();return;}const speak=e.target.closest('.speak');if(speak){const phrase=speak.closest('.sentence')?.querySelector('.said')?.textContent;if(phrase)play(phrase);}});
  $('lessonNavToggle').addEventListener('click',()=>{navExpanded=!navExpanded;renderNav(matches());});
  function resetNavAndRender(){navExpanded=false;render();}
  $('search').addEventListener('input',resetNavAndRender);$('date').addEventListener('change',resetNavAndRender);
  $('refresh').addEventListener('click',refresh);
  $('privateKey').addEventListener('change',async e=>{const f=e.target.files?.[0];if(!f)return;safeStatus('개인 키 확인 중…');try{if(!pack)pack=await getPack();await unlockWith(await readPem(f),true)}catch(error){safeStatus('키를 사용할 수 없습니다. 파일이 맞는지 확인하세요. ('+error.message+')')}finally{e.target.value=''}});
  $('forgetKey').addEventListener('click',async()=>{if(!confirm('이 기기에 저장된 개인 키를 삭제할까요? 다시 열려면 복구용 .pem 파일이 필요합니다.'))return;await dbClear();currentKey=null;lessons=[];$('locked').hidden=false;$('content').hidden=true;$('stats').hidden=true;('speechSynthesis' in window)&&speechSynthesis.cancel();safeStatus('이 기기에 저장된 키를 삭제했습니다.');});
  $('startPractice').addEventListener('click',()=>{practiceQueue=cards();practiceIndex=0;renderPractice();});
  $('showAnswer').addEventListener('click',()=>{$('pAnswerBox').hidden=false;});$('skip').addEventListener('click',nextCard);
  $('markWrong').addEventListener('click',()=>grade(true));$('markRight').addEventListener('click',()=>grade(false));$('speakAnswer').addEventListener('click',()=>play(practiceQueue[practiceIndex]?.a||''));
  refresh();
})();