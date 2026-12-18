from pathlib import Path
import base64, json, re, sys
root=Path(__file__).resolve().parents[1]
files=['index.html','assets/app.css','assets/app.js','data/lessons.enc.json','data/additions.json','keys/reader_public.pem','scripts/build_encrypted.py','scripts/add_lesson.py','.nojekyll']
for f in files:
    assert (root/f).is_file(),f'Missing {f}'
content=json.loads((root/'data/lessons.enc.json').read_text())
assert content['format']=='ELW1'
assert content['alg']=='RSA-OAEP-SHA256+AES-256-GCM+gzip'
for field in ('ciphertext','iv','wrappedKey'):
    assert base64.b64decode(content[field],validate=True)
assert len(base64.b64decode(content['iv']))==12
assert len(base64.b64decode(content['wrappedKey']))==384
assert not any((root/'keys').glob('*private*')), 'Private key was found in the public key directory!'
for item in root.rglob('*'):
    if item.is_file() and '.git' not in item.parts:
        assert not re.search(r'(?m)^-----BEGIN (RSA )?PRIVATE KEY-----',item.read_text(errors='replace')),f'Private key material in {item}'
assert '"lessons"' not in (root/'data/lessons.enc.json').read_text(), 'Unexpected plaintext dataset keys'
assert '<html' not in (root/'data/lessons.enc.json').read_text()
print('SITE_PUBLIC_ENCRYPTED_CHECK_OK',content['keyId'])

manifest=json.loads((root/'data/additions.json').read_text())
assert manifest['format']=='ELW1-additions' and manifest['schema']==1 and isinstance(manifest['records'],list)
assert len(set(manifest['records']))==len(manifest['records'])

# Agent-S S13: synthetic Git transition, independent of the production ledger.
import subprocess, tempfile
sys.path.insert(0,str(root/'scripts'))
from agent_guard import verify_append_transition
with tempfile.TemporaryDirectory(prefix='elw-append-guard-') as td:
    t=Path(td)
    def put(path,contents):
        p=t/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(contents)
    def git(*args):
        subprocess.run(['git','-C',td,*args],check=True,capture_output=True)
    one='data/records/'+'1'*32+'.enc.json'
    two='data/records/'+'2'*32+'.enc.json'
    def manifest(paths):
        put('data/additions.json',json.dumps({'format':'ELW1-additions','schema':1,'records':paths}).encode())
    git('init','-q')
    put('data/lessons.enc.json',b'synthetic baseline')
    put('data/baseline_docs.sha256.json',b'synthetic fingerprints')
    put('keys/reader_public.pem',b'synthetic public key')
    put(one,b'synthetic first sealed record')
    manifest([one])
    git('add','.')
    git('-c','user.name=Agent-S Test','-c','user.email=agent@example.invalid','commit','-qm','synthetic')
    assert verify_append_transition(t,'HEAD'), 'No-change transition must pass'
    put(two,b'synthetic second sealed record')
    manifest([one,two])
    assert verify_append_transition(t,'HEAD'), 'Append-only transition must pass'
    put(one,b'mutated first record')
    assert not verify_append_transition(t,'HEAD'), 'Existing ciphertext mutation must fail'
    put(one,b'synthetic first sealed record')
    manifest([two,one])
    assert not verify_append_transition(t,'HEAD'), 'Manifest reordering must fail'
    manifest([one,two])
    put('data/lessons.enc.json',b'mutated baseline')
    assert not verify_append_transition(t,'HEAD'), 'Baseline mutation must fail'
    put('data/lessons.enc.json',b'synthetic baseline')
    put('unrelated.txt',b'synthetic extra')
    assert not verify_append_transition(t,'HEAD'), 'Unrelated files must fail'
    (t/'unrelated.txt').unlink()
    assert verify_append_transition(t,'HEAD')
    (t/one).unlink()
    assert not verify_append_transition(t,'HEAD'), 'Deletion must fail'
print('AGENT_S_APPEND_TRANSITION_TESTS_PASS')
