#!/usr/bin/env python3
"""Mobile UI smoke test with browser-network isolation.

This environment blocks Chromium navigation, so the test loads the *unaltered*
application JavaScript into a synthetic document and mocks network/WebCrypto
responses with synthetic lessons by default, or a locally decrypted baseline
when --private-key is explicitly supplied.

Actual AES/RSA cryptography is separately checked by Agent-S S08.
Browser secure-origin, on-device Key persistence, and live Pages serving require
real-device or external hosted-site verification; this test does NOT claim those.
Private key and screenshots must remain outside public Git.
"""
import argparse
import base64
import copy
import gzip
import json
import re
from pathlib import Path
from datetime import date, timedelta
import os
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def get_payload(key_file):
    from cryptography.hazmat.primitives.serialization import load_pem_private_key
    from cryptography.hazmat.primitives.asymmetric import padding as pad
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    env=json.loads((ROOT/'data/lessons.enc.json').read_text())
    raw=lambda x:base64.b64decode(env[x])
    prv=load_pem_private_key(Path(key_file).read_bytes(),password=None)
    aes=prv.decrypt(raw('wrappedKey'),pad.OAEP(mgf=pad.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    plain=gzip.decompress(AESGCM(aes).decrypt(raw('iv'),raw('ciphertext'),None))
    return json.loads(plain)

def synthetic_payload():
    lessons=[]
    for i in range(16):
        ident=f'synthetic-lesson-{i:02d}'
        d=(date(2026,12,15)-timedelta(days=i)).isoformat()
        title='Synthetic housework exercise' if i==9 else f'Synthetic lesson {i+1}'
        tabs={
            'sentences':'<div class="sentence"><button class="speak">Listen</button><p class="said">Practice this sentence.</p></div>',
            'vocab':''.join('<div class="vitem">Synthetic word</div>' for _ in range(10)),
            'expansion':''.join('<details><summary>Synthetic practice</summary><p>Answer</p></details>' for _ in range(12)),
            'quiz':''.join('<details><summary>Synthetic quiz</summary><p>Answer</p></details>' for _ in range(4 if i<13 else 3))
        }
        cards=[{'id':ident+':writing:1','type':'writing','q':'Write','a':'Answer'}]
        cards.extend({'id':f'{ident}:expansion:{j}','type':'expansion','q':'Practice','a':'Answer'} for j in range(12))
        cards.extend({'id':f'{ident}:quiz:{j}','type':'quiz','q':'Quiz','a':'Answer'} for j in range(4 if i<13 else 3))
        lessons.append({'id':ident,'date':d,'title':title,'doc':None,'tabs':tabs,'cards':cards})
    return {'schema':1,'lessons':lessons,'counts':{'lessons':16,'expressions':160,'expansion':192,'quiz':61,'writing':16}}

def run(private_key=None,screenshots=None):
    data=get_payload(private_key) if private_key else synthetic_payload()
    # Fake WebCrypto only for the UI test, so UI uses real, unchanged application JS.
    zipped=gzip.compress(json.dumps(data,ensure_ascii=False,separators=(',',':')).encode('utf8'))
    gz64=base64.b64encode(zipped).decode()
    extra=copy.deepcopy(data['lessons'][0]);old=extra['id'];extra['id']='synthetic-increment-001';extra['date']='2027-01-01';extra['title']='Synthetic append test'
    for card in extra['cards']:
        card['id']=card['id'].replace(old,extra['id'],1)
    second={'schema':1,'lessons':[extra],'counts':{'lessons':1,'expressions':10,'expansion':12,'quiz':4,'writing':1}}
    extra64=base64.b64encode(gzip.compress(json.dumps(second,ensure_ascii=False,separators=(',',':')).encode('utf8'))).decode()
    with sync_playwright() as pl:
        browser=pl.chromium.launch(headless=True,executable_path=os.environ.get('ELW_CHROMIUM_EXECUTABLE') or None,args=['--no-sandbox'])
        context=browser.new_context(viewport={'width':390,'height':844},device_scale_factor=2,is_mobile=True,has_touch=True)
        page=context.new_page()
        errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
        template=(ROOT/'index.html').read_text('utf-8')
        # CSP is still checked by Agent-S; remove only in this synthetic test to
        # permit injecting the locally served application without page navigation.
        template=re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', '',template)
        template=template.replace('<script defer src="assets/app.js"></script>','')
        page.set_content(template)
        page.add_style_tag(content=(ROOT/'assets/app.css').read_text('utf-8'))
        page.evaluate('''({base,additional}) => {
           const zipped=Uint8Array.from(atob(base),c=>c.charCodeAt(0));
           const extraZipped=Uint8Array.from(atob(additional),c=>c.charCodeAt(0));
           const root={format:'ELW1',wrappedKey:'YQ==',iv:'AQIDBAUGBwgJCgsM',ciphertext:'QQ=='};
           const extra={...root,ciphertext:'Qg=='};
           window.__incrementalMode=false;
           window.fetch=async (url) => {
             const path=String(url);
             if(path.includes('data/additions.json'))return {ok:true,json:async()=>({format:'ELW1-additions',schema:1,records:window.__incrementalMode?['data/records/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa.enc.json']:[]})};
             return {ok:true,json:async()=>path.includes('data/records/')?extra:root};
           };
           Object.defineProperty(window,'crypto',{configurable:true,value:{subtle:{
              importKey: async ()=>({type:'non-exportable-test-key'}),
              decrypt: async (algorithm,key,buffer)=>algorithm.name==='RSA-OAEP'?new Uint8Array(32).buffer:(new Uint8Array(buffer)[0]===66?extraZipped.buffer:zipped.buffer)
           }}});
        }''',{'base':gz64,'additional':extra64})
        assert page.locator('#locked').is_visible()
        assert not page.locator('#content').is_visible()
        page.add_script_tag(content=(ROOT/'assets/app.js').read_text('utf-8'))
        # Fake a user-selected PEM file; the file is never exposed to the page.
        page.locator('#privateKey').set_input_files(files=[{'name':'recovery.pem','mimeType':'text/plain','buffer':b'-----BEGIN PRIVATE KEY-----\nTEST\n-----END PRIVATE KEY-----'}])
        page.locator('#stats').wait_for(state='visible',timeout=10000)
        assert page.locator('#s-lessons').inner_text()=='16'
        assert page.locator('#s-vocab').inner_text()=='160'
        assert page.locator('#s-exp').inner_text()=='192'
        assert page.locator('#s-quiz').inner_text()=='61'
        assert page.locator('.lesson-btn').count()==3
        toggle=page.locator('#lessonNavToggle')
        assert toggle.get_attribute('aria-expanded')=='false'
        assert page.locator('#recordCount').inner_text()=='3 / 16건 표시'
        toggle.click()
        assert page.locator('.lesson-btn').count()==16
        assert toggle.get_attribute('aria-expanded')=='true'
        assert page.locator('#lessonNav').evaluate('(e) => e.scrollHeight > e.clientHeight')
        older=page.locator('.lesson-btn').nth(9)
        old_id=older.get_attribute('data-id')
        older.click()
        toggle.click()
        assert page.locator('.lesson-btn').count()==3
        assert page.locator('.lesson-btn[aria-pressed="true"]').get_attribute('data-id')==old_id
        assert toggle.get_attribute('aria-expanded')=='false'
        assert '2026-12-15' in page.locator('#lastDate').inner_text()
        page.locator('#search').fill('housework')
        assert 0<page.locator('.lesson-btn').count()<=3
        if not private_key:
            assert page.locator('.lesson-btn').count()==1
            assert 'housework' in page.locator('.lesson-btn').inner_text()
            assert toggle.is_hidden()
        page.locator('#search').fill('this-string-cannot-match-a-synthetic-lesson')
        assert page.locator('.lesson-btn').count()==0
        assert toggle.is_hidden()
        assert '검색 결과가 없습니다' in page.locator('#detail').inner_text()
        page.locator('#search').fill('')
        page.locator('#date').select_option('2026-12-15')
        assert page.locator('.lesson-btn').count()==1
        assert toggle.is_hidden()
        page.locator('#date').select_option('')
        assert page.locator('.lesson-btn').count()==3
        page.locator('button[data-tab="vocab"]').first.click()
        assert page.locator('.lesson-body .vitem').count()==10
        page.locator('button[data-tab="expansion"]').first.click()
        assert page.locator('.lesson-body details').count()==12
        page.locator('button[data-tab="quiz"]').first.click()
        assert page.locator('.lesson-body details').count()==4
        page.locator('button[data-tab="sentences"]').first.click()
        assert page.locator('.lesson-body .speak').count()>0
        page.locator('#practiceMode').select_option('expansion')
        page.locator('#startPractice').click()
        assert page.locator('#practiceCard').is_visible()
        page.locator('#showAnswer').click()
        assert page.locator('#pAnswerBox').is_visible()
        page.locator('#markWrong').click()
        page.locator('#practiceMode').select_option('wrong')
        page.locator('#startPractice').click()
        assert page.locator('#practiceCard').is_visible(),'Wrong-answer pool not saved'
        page.locator('#showAnswer').click()
        page.locator('#markRight').click()
        # Simulate a new encrypted record appearing on GitHub and refreshing.
        page.evaluate('window.__incrementalMode=true')
        page.locator('#refresh').click()
        page.wait_for_function("document.getElementById('s-lessons').textContent === '17'")
        assert page.locator('#s-lessons').inner_text()=='17'
        assert page.locator('#s-vocab').inner_text()=='170'
        assert page.locator('#s-exp').inner_text()=='204'
        assert page.locator('#s-quiz').inner_text()=='65'
        assert page.locator('.lesson-btn').count()==3
        assert page.locator('#recordCount').inner_text()=='3 / 17건 표시'
        toggle.click()
        assert page.locator('.lesson-btn').count()==17
        toggle.click()
        assert page.locator('.lesson-btn').count()==3
        assert '2027-01-01' in page.locator('#lastDate').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth + 1'),'Mobile horizontal overflow'
        if screenshots:
            Path(screenshots).mkdir(parents=True,exist_ok=True)
            page.screenshot(path=str(Path(screenshots)/'mobile_unlocked.png'),full_page=True)
        assert not errors,errors
        browser.close()
        print('MOBILE_UI_MOCK_SMOKE_PASS: 16→17 lessons after encrypted append, 160→170 expressions, 192→204 expansions, 61→65 quizzes; search, date, compact expand/collapse, older selection, tabs, practice, refresh, responsive')

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--private-key',help='Optional trusted local reader key; omit for synthetic UI-only smoke');p.add_argument('--screenshots');a=p.parse_args();run(a.private_key,a.screenshots)