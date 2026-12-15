#!/usr/bin/env python3
"""Read one specifically shared Google Drive folder; add ONLY encrypted new lessons.

No Google creds, private RSA key, Docs plaintext, or access tokens are written
into GitHub, reports, logs, or project workspace. Abort without partial updates
on any unexpected or unparseable English-record document.
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path
from typing import Protocol

from lesson_from_docs import convert_doc,lines_from_doc_json
from add_lesson import validate_lesson
from build_encrypted import encrypt

ROOT=Path(__file__).resolve().parents[1]
GOOGLE_DRIVE_API='https://www.googleapis.com/drive/v3/files'
GOOGLE_DOCS_API='https://docs.googleapis.com/v1/documents'
DOC_MIME='application/vnd.google-apps.document'
TITLE=re.compile(r'^20\d\d-\d\d-\d\d_영어작문_')
RECORD_PATH=re.compile(r'^data/records/[0-9a-f]{32}\.enc\.json$')
BASELINE_FILE='data/baseline_docs.sha256.json'
MAX_FILES=3000
MAX_PAGES=10
MAX_LESSON_CHARS=200000

class SyncDiagnosticError(RuntimeError):
    """Safe, allowlisted operational code; never carries Google API response text."""
    def __init__(self, code, details=''):
        if not re.fullmatch(r'[A-Z][A-Z0-9_]{2,70}',code):
            raise ValueError('Invalid diagnostic code')
        self.code=code
        # Only strictly numeric details, never user strings, document metadata or URLs.
        self.details=details if re.fullmatch(r'(?:[a-z_]+=[0-9]+)(?: [a-z_]+=[0-9]+)*',details) else ''
        super().__init__(self.code)


def digest_id(doc_id):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{20,150}',doc_id):raise ValueError('Invalid document identifier')
    return hashlib.sha256(doc_id.encode('utf-8')).hexdigest()

def opaque_path(doc_id):return 'data/records/'+digest_id(doc_id)[:32]+'.enc.json'

class Reader(Protocol):
    def list_docs(self,folder_id):... 
    def get_doc(self,doc_id):...

class GoogleReader:
    def __init__(self,credentials_json):
        # Deliberately import only during configured sync, not during static CI tests.
        from google.oauth2.service_account import Credentials
        from google.auth.transport.requests import AuthorizedSession
        try:
            data=json.loads(credentials_json)
        except (TypeError,ValueError):
            raise SyncDiagnosticError('CREDENTIAL_JSON_INVALID') from None
        if not isinstance(data,dict) or data.get('type')!='service_account' or not data.get('client_email') or not data.get('private_key'):
            raise SyncDiagnosticError('CREDENTIAL_JSON_NOT_SERVICE_ACCOUNT')
        try:
            creds=Credentials.from_service_account_info(data,scopes=['https://www.googleapis.com/auth/drive.readonly'])
        except (ValueError,TypeError,KeyError):
            raise SyncDiagnosticError('CREDENTIAL_KEY_INVALID') from None
        self.session=AuthorizedSession(creds)
    def _get(self,url,params=None):
        from requests.exceptions import RequestException,HTTPError
        from google.auth.exceptions import GoogleAuthError
        stage='DOCS' if url.startswith(GOOGLE_DOCS_API) else 'DRIVE'
        for attempt in range(3):
            try:
                r=self.session.get(url,params=params,timeout=25)
                if r.status_code in (429,500,502,503,504) and attempt<2:
                    continue
                r.raise_for_status()
                obj=r.json()
                if not isinstance(obj,dict):
                    raise SyncDiagnosticError(stage+'_RESPONSE_INVALID')
                return obj
            except GoogleAuthError:
                # Never log token exchanges or the provider's error response.
                raise SyncDiagnosticError('GOOGLE_TOKEN_EXCHANGE_FAILED') from None
            except HTTPError as exc:
                status=exc.response.status_code if exc.response is not None else 0
                # Status only; response URL, provider message and IDs stay private.
                code=status if status in (400,401,403,404,429,500,502,503,504) else 'OTHER'
                raise SyncDiagnosticError(stage+'_HTTP_'+str(code)) from None
            except RequestException:
                if attempt==2:
                    raise SyncDiagnosticError(stage+'_NETWORK_FAILURE') from None
        raise SyncDiagnosticError(stage+'_UNAVAILABLE')
    def list_docs(self,folder_id):
        if not re.fullmatch(r'[a-zA-Z0-9_-]{15,150}',folder_id):raise SyncDiagnosticError('DRIVE_FOLDER_ID_INVALID')
        all_docs=[];token=None;tokens=set()
        for _ in range(MAX_PAGES):
            params={'q':f"'{folder_id}' in parents and trashed = false and mimeType = '{DOC_MIME}'",
                    'fields':'nextPageToken,files(id,name,mimeType,modifiedTime)',
                    'pageSize':500,'spaces':'drive','supportsAllDrives':'true','includeItemsFromAllDrives':'true'}
            if token:params['pageToken']=token
            response=self._get(GOOGLE_DRIVE_API,params)
            rows=response.get('files')
            if not isinstance(rows,list):raise ValueError('Missing Drive files listing')
            all_docs.extend(rows)
            if len(all_docs)>MAX_FILES:raise ValueError('Drive source too large; review scope')
            next_token=response.get('nextPageToken')
            if not next_token:return all_docs
            if next_token in tokens:raise ValueError('Repeated Drive pagination token')
            tokens.add(next_token);token=next_token
        raise ValueError('Drive listing exceeded page cap')
    def get_doc(self,doc_id):
        from urllib.parse import quote
        return self._get(GOOGLE_DOCS_API+'/'+quote(doc_id,safe=''),{'includeTabsContent':'true'})

def read_state(root):
    baseline=json.loads((root/BASELINE_FILE).read_text('utf-8'))
    if set(baseline)!={'schema','hashes'} or baseline['schema']!=1 or not isinstance(baseline['hashes'],list) or len(baseline['hashes'])!=16 or len(set(baseline['hashes']))!=16 or not all(re.fullmatch(r'[0-9a-f]{64}',x) for x in baseline['hashes']):
        raise ValueError('Invalid baseline fingerprint ledger')
    man=json.loads((root/'data/additions.json').read_text('utf-8'))
    if man.get('format')!='ELW1-additions' or man.get('schema')!=1 or not isinstance(man.get('records'),list):raise ValueError('Invalid append manifest')
    actual=sorted(str(x.relative_to(root)) for x in (root/'data/records').glob('*.enc.json')) if (root/'data/records').is_dir() else []
    if len(man['records'])!=len(set(man['records'])) or sorted(man['records'])!=actual or not all(RECORD_PATH.fullmatch(x) for x in man['records']):raise ValueError('Inconsistent existing encrypted records')
    return baseline,man

def sync(reader:Reader,folder_id:str,root=ROOT,dry_run=False):
    root=Path(root)
    try:
        baseline,man=read_state(root)
    except (OSError,ValueError,KeyError,TypeError):
        raise SyncDiagnosticError('LOCAL_ENCRYPTED_LEDGER_INVALID') from None
    docs=reader.list_docs(folder_id)
    if not isinstance(docs,list):raise ValueError('Invalid Drive listing')
    docs=[d for d in docs if TITLE.match(str(d.get('name',''))) and d.get('mimeType',DOC_MIME)==DOC_MIME]
    ids=[]
    for d in docs:
        if not isinstance(d,dict):raise ValueError('Invalid Drive metadata')
        ids.append(digest_id(d.get('id','')))
    if len(set(ids))!=len(ids):raise ValueError('Duplicate Google Docs in folder listing')
    # Fail closed if the shared folder is partial or the service account sees only some of the 16 base docs.
    missing=set(baseline['hashes'])-set(ids)
    if missing:
        raise SyncDiagnosticError('BASELINE_DOCS_NOT_VISIBLE',
                                  f'visible_docs={len(docs)} missing_baseline={len(missing)}')
    existing=set(man['records']);todo=[]
    for doc in docs:
        if digest_id(doc['id']) in baseline['hashes']:continue
        path=opaque_path(doc['id'])
        if path in existing:continue
        if (root/path).exists():raise ValueError('Unlisted encrypted record already present')
        todo.append(doc)
    # Stable order matters for reproducibility and human review, never log titles or text.
    todo.sort(key=lambda d:(str(d.get('name','')),str(d['id'])))
    lessons=[]
    for d in todo:
        document=reader.get_doc(d['id'])
        text=lines_from_doc_json(document)
        if not text or sum(len(x) for x in text)>MAX_LESSON_CHARS:raise ValueError('Empty or oversized Google Doc')
        try:
            lesson=convert_doc(text,d['id'],d['name'])
        except (ValueError,KeyError,TypeError,IndexError):
            raise SyncDiagnosticError('NEW_DOC_FORMAT_UNSUPPORTED') from None
        lessons.append(lesson)
    if dry_run:return {'result':'DRY_RUN','source_docs':len(docs),'new_records':len(lessons),'existing_records':len(existing)}
    if not lessons:return {'result':'NO_CHANGES','source_docs':len(docs),'new_records':0,'existing_records':len(existing)}
    # Pre-validate, then encrypt everything in memory before ANY source data is written to disk.
    from cryptography.hazmat.primitives import serialization
    pub=root/'keys/reader_public.pem'
    if not pub.is_file():raise ValueError('Public key missing')
    ciphertexts={}
    for lesson in lessons:
        lesson=validate_lesson(lesson)
        payload={'schema':1,'lessons':[lesson],'counts':{'lessons':1,'expressions':10,'expansion':12,'quiz':4,'writing':1}}
        ciphertexts[opaque_path(lesson['id'])]=json.dumps(encrypt(payload,pub),ensure_ascii=False,separators=(',',':'))+'\n'
    # Stage sealed files only. If any exception occurs the repository remains unchanged.
    with tempfile.TemporaryDirectory(prefix='elw-sealed-') as td:
        stage=Path(td)
        for path,value in ciphertexts.items():
            target=stage/path;target.parent.mkdir(parents=True,exist_ok=True);target.write_text(value,'utf-8')
        updated=dict(man);updated['records']=man['records']+sorted(ciphertexts)
        stage_manifest=stage/'data/additions.json';stage_manifest.parent.mkdir(parents=True,exist_ok=True)
        stage_manifest.write_text(json.dumps(updated,ensure_ascii=False,separators=(',',':'))+'\n','utf-8')
        # Copy immutable encrypted files first, manifest last; only Git commit makes them visible.
        for path in sorted(ciphertexts):
            target=root/path;target.parent.mkdir(parents=True,exist_ok=True)
            if target.exists():raise ValueError('Concurrent append detected; abort')
            target.write_bytes((stage/path).read_bytes())
        (root/'data/additions.json').write_bytes(stage_manifest.read_bytes())
    return {'result':'APPENDED','source_docs':len(docs),'new_records':len(lessons),'existing_records':len(existing)+len(lessons)}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--root',default=str(ROOT));parser.add_argument('--folder-id',required=True)
    parser.add_argument('--dry-run',action='store_true')
    parser.add_argument('--report',default=None)
    args=parser.parse_args()
    creds=os.environ.get('ENGLISH_DRIVE_SA_JSON')
    if not creds:raise SystemExit('Drive service-account secret is missing; no changes were made')
    # Prevent accidental leakage through error handlers or shell traces.
    try:
        result=sync(GoogleReader(creds),args.folder_id,args.root,args.dry_run)
        if args.report: Path(args.report).write_text(json.dumps(result,sort_keys=True)+'\n','utf-8')
        print('DRIVE_SYNC',json.dumps(result,sort_keys=True))
    except SyncDiagnosticError as exc:
        # Only known allowlisted codes and numeric counts go to public Actions logs.
        print(f'DRIVE_SYNC_BLOCKED code={exc.code}'+(f' {exc.details}' if exc.details else ''))
        raise SystemExit(2) from None
    except Exception:
        print('DRIVE_SYNC_BLOCKED code=UNCLASSIFIED_FAILURE; no source data logged')
        raise SystemExit(2) from None

if __name__=='__main__':main()