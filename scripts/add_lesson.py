#!/usr/bin/env python3
"""Add exactly one *new* encrypted lesson without reading the old private data.

Input is a private local JSON with the same single-lesson fields as the existing
archive (id, date, title, doc, tabs, cards). Never upload that JSON to GitHub.
Only the RSA PUBLIC key is needed, and files are published after Agent-S checks.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
from bs4 import BeautifulSoup
from build_encrypted import encrypt,clean_html

ROOT=Path(__file__).resolve().parents[1]
PATTERN=re.compile(r'^data/records/[0-9a-f]{32}\.enc\.json$')

def validate_lesson(data):
    required={'id','date','title','doc','tabs','cards'}
    if set(data)!=required: raise ValueError('Unexpected/missing lesson fields')
    lesson_id=data['id']
    if not isinstance(lesson_id,str) or not (2<=len(lesson_id)<=120):raise ValueError('Invalid ID')
    if not re.fullmatch(r'20\d\d-\d\d-\d\d',str(data['date'])):raise ValueError('Invalid date')
    if not isinstance(data['title'],str) or not 1<=len(data['title'])<=160:raise ValueError('Invalid title')
    doc=data['doc']
    if doc is not None and (not isinstance(doc,str) or not re.fullmatch(r'https://docs\.google\.com/document/d/[-_A-Za-z0-9]+(?:/edit)?',doc)):raise ValueError('Invalid Google Doc URL')
    if not isinstance(data['tabs'],dict) or set(data['tabs'])!={'sentences','vocab','expansion','quiz'}:raise ValueError('Invalid tabs')
    tabs={}
    for name,raw in data['tabs'].items():
        if not isinstance(raw,str) or not raw.strip():raise ValueError(f'Empty tab: {name}')
        tabs[name]=clean_html(raw)
    if len(BeautifulSoup(tabs['vocab'],'html.parser').select('.vitem'))!=10:raise ValueError('Require exactly 10 expressions')
    if len(BeautifulSoup(tabs['expansion'],'html.parser').select('details'))!=12:raise ValueError('Require exactly 12 expansion items')
    if len(BeautifulSoup(tabs['quiz'],'html.parser').select('details'))!=4:raise ValueError('Require exactly 4 quiz items')
    cards=data['cards']
    if not isinstance(cards,list) or len(cards)!=17:raise ValueError('Expected 1 writing, 12 expansion, 4 quiz cards')
    ids=[]
    for c in cards:
        if not isinstance(c,dict) or not {'id','type','q','a'}.issubset(c) or c['type'] not in ('writing','expansion','quiz') or not c['q'] or not c['a']:
            raise ValueError('Invalid practice card')
        if not c['id'].startswith(lesson_id+':'):raise ValueError('Card belongs to wrong lesson')
        ids.append(c['id'])
    if len(set(ids))!=len(ids):raise ValueError('Duplicate cards')
    if {t:sum(c['type']==t for c in cards) for t in ('writing','expansion','quiz')}!={'writing':1,'expansion':12,'quiz':4}:
        raise ValueError('Invalid card type counts')
    return {**data,'tabs':tabs}

def add(input_file,public_key,root):
    root=Path(root)
    lesson=validate_lesson(json.loads(Path(input_file).read_text(encoding='utf-8')))
    manifest_path=root/'data/additions.json'
    manifest=json.loads(manifest_path.read_text(encoding='utf8'))
    if manifest.get('format')!='ELW1-additions' or manifest.get('schema')!=1 or not isinstance(manifest.get('records'),list):
        raise ValueError('Invalid manifest')
    lid=hashlib.sha256(lesson['id'].encode('utf8')).hexdigest()[:32]
    rel=f'data/records/{lid}.enc.json'
    if rel in manifest['records'] or (root/rel).exists():raise ValueError('Already appended; duplicate rejected')
    payload={'schema':1,'lessons':[lesson], 'counts':{'lessons':1,'expressions':10,'expansion':12,'quiz':4,'writing':1}}
    result=encrypt(payload,public_key)
    dest=root/rel
    dest.parent.mkdir(parents=True,exist_ok=True)
    # Write immutable record first. If interrupted before manifest update,
    # Agent-S will flag the orphan record and stop the publish.
    dest.write_text(json.dumps(result,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    manifest['records'].append(rel)
    manifest_path.write_text(json.dumps(manifest,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf8')
    print('ENCRYPTED_RECORD_ADDED',rel,'total_new_records',len(manifest['records']))
    return rel

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',required=True);p.add_argument('--public-key',default=str(ROOT/'keys/reader_public.pem'));p.add_argument('--root',default=str(ROOT));a=p.parse_args()
    add(a.source,a.public_key,a.root)