"""Synthetic incremental publishing test: no user's plaintext is needed or saved."""
import json
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from add_lesson import add

with tempfile.TemporaryDirectory(prefix='english-test-') as d:
    base=Path(d);(base/'data/records').mkdir(parents=True)
    (base/'data/additions.json').write_text('{"format":"ELW1-additions","schema":1,"records":[]}')
    tpl=lambda label:f'<details><summary>{label}</summary><p>Example answer</p></details>'
    item={'id':'synthetic-test-001','date':'2026-01-01','title':'Synthetic test only','doc':None,
        'tabs':{'sentences':'<p>Synthetic test</p>','vocab':''.join('<div class="vitem">word</div>' for _ in range(10)),
           'expansion':''.join(tpl('practice') for _ in range(12)), 'quiz':''.join(tpl('quiz') for _ in range(4))},
        'cards':[{'id':'synthetic-test-001:writing:1','type':'writing','q':'Synthetic','a':'Synthetic answer'}]+
        [{'id':f'synthetic-test-001:expansion:{i}','type':'expansion','q':'Practice','a':'Example'} for i in range(1,13)]+
        [{'id':f'synthetic-test-001:quiz:{i}','type':'quiz','q':'Quiz','a':'Answer'} for i in range(1,5)]}
    private=base/'test-private-input.json';private.write_text(json.dumps(item))
    filename=add(private,ROOT/'keys/reader_public.pem',base)
    manifest=json.loads((base/'data/additions.json').read_text())
    assert len(manifest['records'])==1 and manifest['records'][0]==filename
    box=json.loads((base/filename).read_text())
    assert box['format']=='ELW1' and 'Synthetic test' not in json.dumps(box)
    try: add(private,ROOT/'keys/reader_public.pem',base)
    except ValueError as e: assert 'duplicate' in str(e)
    else: raise AssertionError('Duplicate should be rejected')
print('INCREMENTAL_ENCRYPTION_TEST_OK')