#!/usr/bin/env python3
"""Agent-S: deterministic independent release supervisor for English Learning Web.

Runs read-only, blocks publish on any FAIL; never logs lesson plaintext or keys.
Use --private-key only on a trusted local computer/session (never in public CI).
"""
from __future__ import annotations
import argparse
import base64
import hashlib
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from html.parser import HTMLParser

ROOT = Path(__file__).resolve().parents[1]
EXPECTED = {'index.html','README.md','assets/app.css','assets/app.js',
    'data/lessons.enc.json','data/additions.json','data/baseline_docs.sha256.json','keys/reader_public.pem','scripts/build_encrypted.py','scripts/add_lesson.py',
    'scripts/agent_guard.py','scripts/sync_drive.py','scripts/lesson_from_docs.py','tests/test_pipeline.py','tests/test_browser_smoke.py','tests/test_append.py','tests/test_drive_sync.py',
    '.github/workflows/validate.yml','.nojekyll','.gitignore',
    'requirements.txt','docs/OPERATIONS.md','docs/DECISIONS.md','docs/GOOGLE_DRIVE_SYNC.md'}
UNSAFE_NAMES = re.compile(r'(?:private.*key|secret|token|\.env|source[_ -]?exports?|unencrypt|google.*export)',re.I)
PRIVATE_MARKER = re.compile(rb'(?m)^\s*-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----')

class Scanner(HTMLParser):
    def __init__(self):
        super().__init__(); self.ids=[]; self.links=[]; self.inline_scripts=0; self.errors=[]
    def handle_starttag(self, tag, attrs):
        a=dict(attrs)
        if a.get('id'): self.ids.append(a['id'])
        if tag=='script':
            if not a.get('src'): self.inline_scripts+=1
            else: self.links.append(a['src'])
        if tag=='link' and a.get('rel')=='stylesheet': self.links.append(a.get('href',''))
        if any(n.lower().startswith('on') for n,v in attrs):self.errors.append('inline event attribute')

def verify_append_transition(root, base):
    """Read-only check against pre-sync Git tree; never emit paths or contents."""
    def git(*args):
        return subprocess.run(['git','-C',str(root),*args],check=True,
                              capture_output=True,timeout=30).stdout
    def original(path):
        return git('show',f'{base}:{path}')
    record_pattern=r'data/records/[a-f0-9]{32}\.enc\.json'
    try:
        old_bytes=original('data/additions.json')
        new_bytes=(root/'data/additions.json').read_bytes()
        old,new=json.loads(old_bytes),json.loads(new_bytes)
        for manifest in (old,new):
            if (set(manifest)!={'format','schema','records'} or manifest['format']!='ELW1-additions'
                or manifest['schema']!=1 or not isinstance(manifest['records'],list)
                or not all(isinstance(p,str) and re.fullmatch(record_pattern,p) for p in manifest['records'])
                or len(set(manifest['records']))!=len(manifest['records'])):
                return False
        before,after=old['records'],new['records']
        if after[:len(before)]!=before:return False
        added=after[len(before):]
        # Old encrypted archive, baseline hashes, public key, and each prior
        # append must be byte-for-byte unchanged, even if still schema-valid.
        for path in ['data/lessons.enc.json','data/baseline_docs.sha256.json','keys/reader_public.pem',*before]:
            if (root/path).is_symlink() or (root/path).read_bytes()!=original(path):return False
        if not added and new_bytes!=old_bytes:return False
        # No unrelated worktree changes (tracked or untracked) may join the commit.
        tracked=git('diff','--no-renames','--name-only','-z',base,'--').split(b'\0')
        untracked=git('ls-files','--others','--exclude-standard','-z').split(b'\0')
        changed={p.decode('utf-8') for p in tracked+untracked if p}
        expected={'data/additions.json',*added} if added else set()
        if changed!=expected:return False
        return all((root/p).is_file() and not (root/p).is_symlink() for p in added)
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError):
        return False

class Guard:
    def __init__(self): self.checks=[]
    def check(self, name, ok, description):
        self.checks.append({'gate':name,'status':'PASS' if ok else 'FAIL','message':description})
    def execute(self, args):
        paths=[x for x in ROOT.rglob('*') if x.is_file() and '.git' not in x.relative_to(ROOT).parts and '__pycache__' not in x.parts]
        paths=[x for x in paths if not any(part.startswith('.pytest_cache') for part in x.parts)]
        unexpected=sorted(str(x.relative_to(ROOT)) for x in paths if str(x.relative_to(ROOT)) not in EXPECTED and not re.fullmatch(r'data/records/[a-f0-9]{32}\.enc\.json',str(x.relative_to(ROOT))))
        missing=sorted(EXPECTED-set(str(x.relative_to(ROOT)) for x in paths))
        self.check('S01_SCOPE',not unexpected and not missing,f'Allowlisted files; unexpected={len(unexpected)}, missing={len(missing)}')
        suspect=[]
        for p in paths:
            n=str(p.relative_to(ROOT))
            if UNSAFE_NAMES.search(n): suspect.append(n)
            if PRIVATE_MARKER.search(p.read_bytes()):suspect.append(n)
        self.check('S02_PRIVACY',not suspect,f'Forbidden secrets/filenames={len(suspect)}')
        env={}
        try:
            env=json.loads((ROOT/'data/lessons.enc.json').read_text('utf-8'))
            fields={'format','alg','keyId','wrappedKey','iv','ciphertext'}
            key_fields=set(env)
            wrapped=base64.b64decode(env['wrappedKey'],validate=True)
            iv=base64.b64decode(env['iv'],validate=True)
            blob=base64.b64decode(env['ciphertext'],validate=True)
            valid=key_fields==fields and env['format']=='ELW1' and env['alg']=='RSA-OAEP-SHA256+AES-256-GCM+gzip' and len(iv)==12 and len(wrapped)==384 and len(blob)>2000 and re.fullmatch(r'[a-f0-9]{20}',env['keyId']) and not any(x in env for x in ('lessons','cards','tabs'))
        except (OSError,KeyError,ValueError,TypeError) as e: valid=False;wrapped=b'';iv=b'';blob=b''
        self.check('S03_CIPHERTEXT',bool(valid),'Encrypted envelope and strict shape/lengths only')
        try:
            from cryptography.hazmat.primitives import serialization
            pub=serialization.load_pem_public_key((ROOT/'keys/reader_public.pem').read_bytes())
            pk=pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
            kid=hashlib.sha256(pk).hexdigest()[:20]
            ok=bool(valid) and pub.key_size==3072 and kid==env['keyId']
        except (ValueError,FileNotFoundError,ModuleNotFoundError,AttributeError): ok=False
        self.check('S04_KEY_MATCH',ok,'Public key matches ciphertext key fingerprint; private key absent')
        # New records must be immutable, encrypted, path-allowlisted and all referenced.
        try:
            manifest=json.loads((ROOT/'data/additions.json').read_text('utf-8'))
            listed=manifest['records']
            disk=sorted(str(p.relative_to(ROOT)) for p in (ROOT/'data/records').glob('*.enc.json')) if (ROOT/'data/records').exists() else []
            records_ok=(manifest['format']=='ELW1-additions' and manifest['schema']==1 and set(manifest)=={'format','schema','records'} and isinstance(listed,list) and len(listed)<=2000 and len(set(listed))==len(listed) and sorted(listed)==disk)
            for item in listed:
                if not re.fullmatch(r'data/records/[0-9a-f]{32}\.enc\.json',item):records_ok=False;break
                r=json.loads((ROOT/item).read_text('utf-8'))
                if r['format']!='ELW1' or r['alg']!=env['alg'] or r['keyId']!=env['keyId'] or len(base64.b64decode(r['iv'],validate=True))!=12 or len(base64.b64decode(r['wrappedKey'],validate=True))!=384 or len(base64.b64decode(r['ciphertext'],validate=True))<=1000 or set(r)!={'format','alg','keyId','iv','wrappedKey','ciphertext'}:records_ok=False;break
        except (OSError,KeyError,ValueError,TypeError):records_ok=False;listed=[]
        self.check('S09_INCREMENTAL',bool(records_ok),f'Incremental manifest and sealed records reconciled: {len(listed)} appended')
        try:
            ledger=json.loads((ROOT/'data/baseline_docs.sha256.json').read_text('utf8'))
            hashes=ledger.get('hashes',[])
            baseline_ok=(set(ledger)=={'schema','hashes'} and ledger['schema']==1 and isinstance(hashes,list)
                         and len(hashes)==16 and len(set(hashes))==16
                         and hashes==sorted(hashes)
                         and all(isinstance(h,str) and re.fullmatch(r'[0-9a-f]{64}',h) for h in hashes))
        except (OSError,ValueError,TypeError): baseline_ok=False
        self.check('S11_BASELINE',baseline_ok,'16 baseline Docs are tracked by SHA-256 identity only')
        try:
            page=(ROOT/'index.html').read_text('utf-8'); js=(ROOT/'assets/app.js').read_text('utf-8')
            parser=Scanner();parser.feed(page)
            ids={'locked','privateKey','content','stats','search','date','rate','refresh','lessonNav','lessonNavToggle','detail','startPractice','practiceScope','practiceMode','practiceCard','markWrong','markRight','forgetKey','practiceStatus','updateStatus'}
            valid_markup=(not parser.errors and not parser.inline_scripts and len(parser.ids)==len(set(parser.ids)) and ids.issubset(parser.ids) and set(parser.links)=={'assets/app.css','assets/app.js'} and all((ROOT/p).is_file() for p in parser.links))
            csp='Content-Security-Policy' in page and "script-src 'self'" in page
            no_external=not re.search(r'\bhttps?://(?!docs\.google\.com)',js)
            self.check('S05_UI',valid_markup and csp and no_external,'Expected controls, unique IDs, CSP, no inline handlers/scripts')
            p=subprocess.run(['node','--check',str(ROOT/'assets/app.js')],capture_output=True,text=True,timeout=20)
            self.check('S06_JS_PARSE',p.returncode==0,'JavaScript syntax verified by Node.js')
        except (OSError,ValueError,subprocess.TimeoutExpired) as e:
            self.check('S05_UI',False,'UI parse error')
            self.check('S06_JS_PARSE',False,'JS static check unavailable')
        wf=(ROOT/'.github/workflows/validate.yml').read_text('utf-8')
        checks_ci=['scripts/agent_guard.py','needs: [sync, check]','needs: [sync, check, package]','deploy-pages@v4','upload-pages-artifact@v3','path: site','schedule:','needs.sync.outputs.configured','test_append.py']
        recovery_condition="needs.check.result == 'success' && github.ref == 'refs/heads/main' && (github.event_name == 'push' || (needs.sync.result == 'success' && needs.sync.outputs.configured == 'true'))"
        self.check('S07_CI',all(x in wf for x in checks_ci) and recovery_condition in wf, 'Push/schedule checks, isolated package job, deploy gated on checks and packaging')
        sync_markers=['scripts/sync_drive.py','ENGLISH_DRIVE_SA_JSON','ENGLISH_DRIVE_FOLDER_ID',
                      'contents: write','python tests/test_drive_sync.py','needs: sync',
                      'needs.sync.outputs.configured', '--append-base HEAD', 'git push origin HEAD:main', '37 15 * * *']
        self.check('S12_DRIVE_AUTOMATION',all(x in wf for x in sync_markers) and
                   'pull_request_target:' not in wf and
                   (ROOT/'scripts/lesson_from_docs.py').is_file() and
                   (ROOT/'scripts/sync_drive.py').is_file(),
                   'Only default-branch scheduled/dispatch read may use Google secrets; no-plaintext pipeline')
        self.check('S10_PAGES_SCOPE', 'path: .' not in wf and 'site/assets' in wf and 'site/data' in wf and 'site/data/records' in wf and 'site/' in wf and all(f'cp {x}' in wf for x in ['index.html .nojekyll site/','assets/app.css assets/app.js site/assets/','data/lessons.enc.json data/additions.json site/data/']), 'GitHub Pages serves minimal static assets and sealed data only')
        if args.append_base:
            self.check('S13_APPEND_ONLY',verify_append_transition(ROOT,args.append_base),
                       'Precommit Git transition preserves baseline, key and every existing ciphertext; only new sealed records and manifest may change')
        if args.private_key:
            try:
                import gzip
                from cryptography.hazmat.primitives.serialization import load_pem_private_key
                from cryptography.hazmat.primitives.asymmetric import padding as asympadding
                from cryptography.hazmat.primitives import hashes
                from cryptography.hazmat.primitives.ciphers.aead import AESGCM
                prv=load_pem_private_key(Path(args.private_key).read_bytes(),password=None)
                aes=prv.decrypt(wrapped,asympadding.OAEP(mgf=asympadding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
                data=json.loads(gzip.decompress(AESGCM(aes).decrypt(iv,blob,None)))
                lessons=data['lessons'];c=data['counts']
                expected_counts={'lessons':len(lessons),'expressions':10*len(lessons),'expansion':sum(sum(x['type']=='expansion' for x in l['cards']) for l in lessons),'quiz':sum(sum(x['type']=='quiz' for x in l['cards']) for l in lessons),'writing':sum(sum(x['type']=='writing' for x in l['cards']) for l in lessons)}
                valid_payload=(data['schema']==1 and c==expected_counts and len(set(x['id'] for x in lessons))==len(lessons) and all(l['date'] and l['title'] and all(v in l['tabs'] for v in ('sentences','vocab','expansion','quiz')) and sum(x['type']=='expansion' for x in l['cards'])==12 for l in lessons))
                all_lessons=list(lessons)
                if records_ok:
                    for path in listed:
                        rec=json.loads((ROOT/path).read_text('utf-8'))
                        secret=prv.decrypt(base64.b64decode(rec['wrappedKey']),asympadding.OAEP(mgf=asympadding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
                        one=json.loads(gzip.decompress(AESGCM(secret).decrypt(base64.b64decode(rec['iv']),base64.b64decode(rec['ciphertext']),None)))
                        valid_payload=valid_payload and one['schema']==1 and len(one['lessons'])==1 and one['counts']=={'lessons':1,'expressions':10,'expansion':12,'quiz':4,'writing':1}
                        all_lessons+=one['lessons']
                valid_payload=valid_payload and len(set(l['id'] for l in all_lessons))==len(all_lessons)
                if args.expected_count: valid_payload=valid_payload and len(all_lessons)==args.expected_count
                total={'lessons':len(all_lessons),'expressions':c['expressions']+len(listed)*10,'expansion':sum(sum(v['type']=='expansion' for v in l['cards']) for l in all_lessons),'quiz':sum(sum(v['type']=='quiz' for v in l['cards']) for l in all_lessons)}
                self.check('S08_DECRYPT_AND_COUNTS',valid_payload,f'Decrypt and reconcile counts: lessons={total["lessons"]}, expressions={total["expressions"]}, expansion={total["expansion"]}, quiz={total["quiz"]}')
            except Exception as e:
                self.check('S08_DECRYPT_AND_COUNTS',False,'Decryption/integrity check failed (no private details logged)')
        summary={'agent':'Agent-S Release Supervisor','policy':'goal-first scope control; security and quality gates; halt on failure','date_utc':datetime.now(timezone.utc).isoformat(),'status':'PASS' if all(c['status']=='PASS' for c in self.checks) else 'BLOCKED','checks':self.checks,'private_key_logged':False}
        if args.report:
            dest=Path(args.report);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
        for c in self.checks:print(f"[{c['status']}] {c['gate']} {c['message']}")
        print('GUARD_RESULT',summary['status'])
        return 0 if summary['status']=='PASS' else 1

if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--append-base',help='Pre-sync Git ref for append-only gate');a.add_argument('--private-key');a.add_argument('--expected-count',type=int,default=0);a.add_argument('--report');sys.exit(Guard().execute(a.parse_args()))