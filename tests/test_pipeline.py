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