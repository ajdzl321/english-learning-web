"""Synthetic no-network regression suite for Google Docs incremental sync."""
from __future__ import annotations
import json
import shutil
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from sync_drive import sync,opaque_path,digest_id,read_state,SyncDiagnosticError,GoogleReader
import importlib.util
from lesson_from_docs import convert_doc,lines_from_doc_json

def make_lines(date='2026-12-16'):
    ko='오늘은 영어 원서를 읽었어.'
    en='I read book today.'
    corr='I read a book in English today.'
    native='I got some reading done today.'
    ls=['영어 학습 기록 | Synthetic reading record',f'학습일: {date} (Asia/Seoul)',
       '형식: 단일 작문 | 발화 1개','1. 사용자 한글 원문 (입력 그대로)',ko,
       '2. 사용자 영어 초안 (입력 그대로)',en,'3. 발화별 교정 및 원어민 회화체 (1턴)',
       '발화 01 | 화자 A',f'한글 의도: {ko}',f'영어 초안: {en}',f'교정본: {corr}',
       f'원어민 회화체: {native}','교정 포인트: 관사를 보충해요.',
       '4. 문장별 교정 (1문장)','문장 01',f'한글 의도: {ko}',f'영어 초안: {en}',
       f'교정본: {corr}',f'원어민 회화체: {native}','교정 포인트: 관사 a를 추가해요.',
       '5. 전체 교정문 (Corrected)','01. A: '+corr,
       '6. 전체 원어민식 문장 (Native-style)','01. A: '+native,
       '7. 핵심 어휘 10개 (뜻 · 쉬운 영어 설명 · 유사 표현 · 예문)']
    for i in range(1,11):ls.append(f'{i:02d}. word{i} — 단어{i} | Easy English: easy meaning | Similar: similar | Example: My word is word{i}.')
    ls+=['8. 어휘 확장 및 문장 응용 연습 (Vocabulary Expansion)','선택 어휘: synthetic']
    for i in range(1,13):ls.append(f'응용 {i:02d} | 유형: 의문 | 한국어: 연습 {i}? | 영어: Practice question {i}? | 패턴: Do you + 동사')
    ls+=['9. 발음·말하기 연습',f'Corrected: {corr}',f'Native-style: {native}',
         '10. 복습 퀴즈']
    for i in range(1,5):ls.append(f'• Quiz {i} (KO): 질문 {i}? / Suggested answer: Answer {i}.')
    return ls

def make_doc(lines):
    return {'body':{'content':[{'paragraph':{'elements':[
        {'textRun':{'content':t[:len(t)//2]}},{'textRun':{'content':t[len(t)//2:]+'\n'}}
    ]}} for t in lines]}}

class FakeReader:
    def __init__(self,base_ids,new_id,corrupt=False,missing=False):
        self.base_ids=base_ids;self.new_ids=[new_id] if isinstance(new_id,str) else list(new_id);self.corrupt=corrupt;self.missing=missing
        self.documents_requested=[]
    def list_docs(self,folder):
        assert folder=='fake_folder_id_123456789012345'
        rows=[{'id':k,'name':f'2026-12-15_영어작문_legacy_{i}','mimeType':'application/vnd.google-apps.document'} for i,k in enumerate(self.base_ids)]
        if self.missing:rows.pop()
        rows.extend({'id':k,'name':'2026-12-16_영어작문_합성테스트','mimeType':'application/vnd.google-apps.document'} for k in self.new_ids)
        return rows
    def get_doc(self,id):
        self.documents_requested.append(id)
        assert id in self.new_ids,'Unexpected doc fetched'
        data=make_lines()
        if self.corrupt:data=[x for x in data if not x.startswith('응용 12')]
        return make_doc(data)

def prepared(root):
    # Never copy the live manifest or real record files. The fixture starts empty
    # regardless of how many records the production checkout already contains.
    (root/'data/records').mkdir(parents=True)
    (root/'data/additions.json').write_text(json.dumps(
        {'format':'ELW1-additions','schema':1,'records':[]}))
    (root/'keys').mkdir()
    shutil.copy(ROOT/'keys/reader_public.pem',root/'keys/reader_public.pem')
    ids=[f'fake_document_base_{i:04d}_A0B1C2D3E4F5G6H7' for i in range(16)]
    (root/'data/baseline_docs.sha256.json').write_text(json.dumps(
        {'schema':1,'hashes':sorted(digest_id(x) for x in ids)}))
    return ids

with tempfile.TemporaryDirectory(prefix='elw-drive-sync-') as temp:
    root=Path(temp);existing_ids=prepared(root)
    new='new_document_20261216_A0B1C2D3E4F5G6H7'
    r=FakeReader(existing_ids,new)
    r1=sync(r,'fake_folder_id_123456789012345',root,True)
    assert r1['result']=='DRY_RUN' and r1['new_records']==1
    assert not (root/opaque_path(new)).exists()
    r2=sync(r,'fake_folder_id_123456789012345',root)
    assert r2['result']=='APPENDED' and r2['existing_records']==1
    assert (root/opaque_path(new)).exists()
    assert 'Practice question 1?' not in (root/opaque_path(new)).read_text()
    assert r.documents_requested==[new,new]
    r3=sync(r,'fake_folder_id_123456789012345',root)
    assert r3['result']=='NO_CHANGES' and r3['new_records']==0
    assert r.documents_requested==[new,new],'Repeated sync re-fetched a previous lesson'
    manifest=json.loads((root/'data/additions.json').read_text())
    assert manifest['records']==[opaque_path(new)]
    # Exercise the exact post-first-append state that failed in the live run.
    first=(root/opaque_path(new)).read_bytes()
    baseline=(root/'data/baseline_docs.sha256.json').read_bytes()
    second='second_document_20261217_A0B1C2D3E4F5G6H7'
    r4=FakeReader(existing_ids,[new,second])
    result=sync(r4,'fake_folder_id_123456789012345',root)
    assert result=={'result':'APPENDED','source_docs':18,'new_records':1,'existing_records':2}
    assert r4.documents_requested==[second]
    assert (root/opaque_path(new)).read_bytes()==first
    assert (root/'data/baseline_docs.sha256.json').read_bytes()==baseline
    assert read_state(root)[1]['records']==[opaque_path(new),opaque_path(second)]
    result=sync(r4,'fake_folder_id_123456789012345',root)
    assert result=={'result':'NO_CHANGES','source_docs':18,'new_records':0,'existing_records':2}
    assert r4.documents_requested==[second]
    # Missing and orphan files must remain fatal, not silently repaired.
    (root/opaque_path(second)).unlink()
    try: sync(r4,'fake_folder_id_123456789012345',root)
    except SyncDiagnosticError as e: assert e.code=='LOCAL_ENCRYPTED_LEDGER_INVALID'
    else: raise AssertionError('Missing sealed file must fail')
    # The original sixteen are untouched.
    assert not (root/'data/lessons.enc.json').exists()

with tempfile.TemporaryDirectory(prefix='elw-drive-failure-') as temp:
    root=Path(temp);existing_ids=prepared(root)
    new='new_document_20261216_A0B1C2D3E4F5G6H7'
    # Failures with an existing sealed record must preserve its bytes and manifest.
    first='already_sealed_20261215_A0B1C2D3E4F5G6H7'
    assert sync(FakeReader(existing_ids,first),'fake_folder_id_123456789012345',root)['result']=='APPENDED'
    snapshot=(root/'data/additions.json').read_bytes()
    first_bytes=(root/opaque_path(first)).read_bytes()
    for invalid,code in [
        (FakeReader(existing_ids,[first,new],corrupt=True),'NEW_DOC_FORMAT_UNSUPPORTED'),
        (FakeReader(existing_ids,[first,new],missing=True),'BASELINE_DOCS_NOT_VISIBLE')]:
        try:sync(invalid,'fake_folder_id_123456789012345',root)
        except SyncDiagnosticError as e: assert e.code==code
        else:raise AssertionError('Expected fail-closed sync failure')
        assert (root/'data/additions.json').read_bytes()==snapshot
        assert (root/opaque_path(first)).read_bytes()==first_bytes
        assert not (root/opaque_path(new)).exists()
    orphan=root/opaque_path(new)
    orphan.write_bytes(first_bytes)
    try:sync(FakeReader(existing_ids,[first,new]),'fake_folder_id_123456789012345',root)
    except SyncDiagnosticError as e: assert e.code=='LOCAL_ENCRYPTED_LEDGER_INVALID'
    else:raise AssertionError('Orphan sealed file must fail')

# Model a checkout with an already populated production index and verify the
# regression fixture still starts empty, without using actual lesson data.
with tempfile.TemporaryDirectory(prefix='elw-fixture-isolation-') as temp:
    work=Path(temp)
    actual_root=ROOT
    try:
        simulated=work/'simulated_checkout'
        prepared(simulated)
        one='already_sealed_20261215_A0B1C2D3E4F5G6H7'
        ids=[f'fake_document_base_{i:04d}_A0B1C2D3E4F5G6H7' for i in range(16)]
        assert sync(FakeReader(ids,one),'fake_folder_id_123456789012345',simulated)['result']=='APPENDED'
        ROOT=simulated
        isolated=work/'fixture'
        prepared(isolated)
        assert read_state(isolated)[1]['records']==[]
        assert not list((isolated/'data/records').iterdir())
        assert read_state(simulated)[1]['records']==[opaque_path(one)]
    finally:
        ROOT=actual_root

# HTML sanitization: source words are text nodes; never execute source HTML.
malicious=make_lines();malicious[4]='Original <script>alert(1)</script> text'
lesson=convert_doc(lines_from_doc_json(make_doc(malicious)),'test_new_doc_12345678901234567890','2026-12-16_영어작문_테스트')
assert '<script>' not in lesson['tabs']['sentences']
assert '&lt;script&gt;' in lesson['tabs']['sentences']
print('DRIVE_SYNC_TESTS_PASS: isolated fixture, dry-run, first/second append, repeat, immutable existing data, missing/orphan ledger, malformed, partial-share, escaping')

# Agent-S: safe diagnostics must carry no API body, IDs, tokens or source text.
with tempfile.TemporaryDirectory(prefix='elw-drive-diagnostic-') as temp:
    root=Path(temp);ids=prepared(root)
    try:
        sync(FakeReader(ids,'new_document_20261216_A0B1C2D3E4F5G6H7',missing=True),
             'fake_folder_id_123456789012345',root)
    except SyncDiagnosticError as e:
        assert e.code=='BASELINE_DOCS_NOT_VISIBLE' and 'missing_baseline=1' in e.details
        assert 'fake_document' not in e.details
    else: raise AssertionError('Missing baseline must return coded safe error')
    if importlib.util.find_spec('google') is not None and importlib.util.find_spec('google.auth') is not None:
        class FakeHTTPResponse:
            status_code=403
            def raise_for_status(self):
                from requests.exceptions import HTTPError
                ex=HTTPError('secret-leaking-provider-body')
                ex.response=self
                raise ex
            def json(self):return {'error':'private'}
        class FakeSession:
            def get(self,url,params=None,timeout=None):return FakeHTTPResponse()
        reader=object.__new__(GoogleReader);reader.session=FakeSession()
        try:reader.list_docs('fake_folder_id_123456789012345')
        except SyncDiagnosticError as e:
            assert e.code=='DRIVE_HTTP_403'
            assert 'secret' not in str(e).lower()
        else:raise AssertionError('403 must be categorized without provider message')
        for credentials in ['not a json','{}', '{"type":"authorized_user"}']:
            try:GoogleReader(credentials)
            except SyncDiagnosticError as e:
                assert e.code in ('CREDENTIAL_JSON_INVALID','CREDENTIAL_JSON_NOT_SERVICE_ACCOUNT')
            else:raise AssertionError('Invalid credentials should not reach Google')
    else:
        print("GOOGLE_AUTH_LOCAL_SKIPPED: dependency tested in GitHub Actions")
print('DRIVE_SYNC_DIAGNOSTICS_PASS: safe codes and source privacy')