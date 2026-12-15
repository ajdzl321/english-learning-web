#!/usr/bin/env python3
"""Build encrypted, browser-readable English lessons from a local dashboard export.

Only the RSA PUBLIC key is needed to update encrypted data.
NEVER commit or distribute the RSA private key.

Usage:
 python scripts/build_encrypted.py --source /path/to/English_Dashboard.html \
   --public-key keys/reader_public.pem --output data/lessons.enc.json
"""
import argparse
import base64
import gzip
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from html import unescape
from pathlib import Path
from urllib.parse import urlparse

import bleach
from bs4 import BeautifulSoup
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.serialization import load_pem_public_key
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
import secrets

ALLOWED_TAGS = ["h2", "h3", "h4", "div", "section", "p", "b", "strong", "em", "i",
    "span", "small", "button", "details", "summary", "pre", "code", "ul", "ol", "li", "a", "blockquote"]
ALLOWED_ATTRS = {
    "*": ["class", "title", "lang", "hidden"],
    "button": ["type", "aria-label"],
    "a": ["href", "target", "rel"],
    "details": ["open"],
}


def clean_html(raw: str) -> str:
    # Truncate excessive untrusted markup and reject active content.
    return bleach.clean(raw, tags=ALLOWED_TAGS, attributes=ALLOWED_ATTRS,
                        protocols=["https"], strip=True, strip_comments=True)


def to_text(node) -> str:
    return node.get_text(' ', strip=True) if node else ''


def summary_and_answer(detail):
    summary = detail.find('summary')
    q = to_text(summary)
    answer = detail.select_one('.said')
    if answer:
        return q, to_text(answer)
    answers = [p for p in detail.find_all('p') if p.get_text(' ', strip=True)]
    if answers:
        a = to_text(answers[-1])
        a = re.sub(r'^(?:suggested answer|정답|영어 정답|예시 답안|영어 답안)\s*:?\s*', '', a, flags=re.I)
        return q, a
    return q, ''


def extract_writing(panel, tab, lesson_id):
    turns = tab.select('.turn')
    # 2026-11-10 has nine independently authored dialogue turns. For other
    # entries, original summaries count one writing exercise per lesson.
    is_dialogue = len(turns) >= 8
    if is_dialogue:
        cards = []
        for i, turn in enumerate(turns, 1):
            sentences = turn.select('.sentence')
            ko = next((to_text(x.find('p')) for x in sentences if '원문' in to_text(x.select_one('.sentence-title'))), '')
            en = next((to_text(x.select_one('.said')) for x in sentences if '교정' in to_text(x.select_one('.sentence-title'))), '')
            native = next((to_text(x.select_one('.said')) for x in sentences if '원어민' in to_text(x.select_one('.sentence-title'))), '')
            if ko and en:
                cards.append({"id": f"{lesson_id}:writing:{i}", "type": "writing", "q": ko, "a": en, "extra": native})
        return cards
    sentences = tab.select('.sentence')
    koreans = [(to_text(s.select_one('.sentence-title')), to_text(s.find('p'))) for s in sentences if s.find('p') and s.find('p').get('lang') == 'ko']
    english = [(to_text(s.select_one('.sentence-title')), to_text(s.select_one('.said'))) for s in sentences if s.select_one('.said')]
    # Prefer the full combined text, rather than the first line-level correction.
    original = next((t for name, t in koreans if '한글' in name and ('원문' in name or '전체' in name)), '')
    if not original:
        original = next((t for name,t in koreans if '한국어' in name), '')
    # The all-in-one correction generally has the longest length.
    corr = max((t for name,t in english if ('교정본' in name or 'Corrected' in name)),key=len,default='')
    natural = max((t for name,t in english if ('원어민' in name or 'Native-style' in name)),key=len,default='')
    if not original or not corr:
        return []
    return [{"id":f"{lesson_id}:writing:1","type":"writing","q":original,"a":corr,"extra":natural}]


def extract(source):
    html = Path(source).read_text(encoding='utf-8-sig')
    soup = BeautifulSoup(html, 'html.parser')
    root_panels = soup.select('section.lesson-panel')
    if not root_panels:
        raise ValueError('No learning panels in input')
    lessons = []
    for p in root_panels:
        lesson_id = p.get('data-key') or p.get('id')
        if not lesson_id:
            raise ValueError('Panel has no stable lesson ID')
        date = re.search(r'20\d{2}-\d{2}-\d{2}', to_text(p.select_one('.lesson-bar')))
        if not date:
            raise ValueError(f'Cannot determine date: {lesson_id}')
        title_el = p.find('h2')
        tabs = {}
        for key in ('sentences','vocab','expansion','quiz'):
            el = p.select_one(f'.lesson-tab[data-content="{key}"]')
            if not el:
                raise ValueError(f'Missing {key} tab: {lesson_id}')
            tabs[key] = clean_html(el.decode_contents())
        cards=[]
        tab_s = p.select_one('.lesson-tab[data-content="sentences"]')
        cards.extend(extract_writing(p, tab_s, lesson_id))
        for kind in ('expansion','quiz'):
            details = p.select(f'.lesson-tab[data-content="{kind}"] details')
            if len(details) != (12 if kind=='expansion' else len(details)):
                raise ValueError(f'Wrong expansion length: {lesson_id}')
            for i, d in enumerate(details,1):
                q, a = summary_and_answer(d)
                if not q or not a:
                    raise ValueError(f'Q/A missing: {lesson_id}/{kind}/{i}')
                cards.append({"id":f"{lesson_id}:{kind}:{i}","type":kind,"q":q,"a":a})
        if len(p.select('.lesson-tab[data-content="expansion"] details')) != 12:
            raise ValueError(f'Expected 12 expansion entries: {lesson_id}')
        meta_link = p.select_one('.lesson-bar a[href^="https://docs.google.com/"]')
        lessons.append({"id":lesson_id,"date":date.group(),"title":to_text(title_el),
                        "doc":meta_link.get('href') if meta_link else None,"tabs":tabs,"cards":cards})
    lessons.sort(key=lambda r:(r['date'],r['id']),reverse=True)
    if len(lessons) != len(set(r['id'] for r in lessons)):
        raise ValueError('Duplicate lesson IDs')
    return {"schema":1,"lessons":lessons,"counts":{
        "lessons":len(lessons),
        "expressions":10*len(lessons),
        "expansion":sum(sum(c['type']=='expansion' for c in r['cards']) for r in lessons),
        "quiz":sum(sum(c['type']=='quiz' for c in r['cards']) for r in lessons),
        "writing":sum(sum(c['type']=='writing' for c in r['cards']) for r in lessons)
    }}


def encrypt(payload, key_path):
    pub_pem = Path(key_path).read_bytes()
    pub = load_pem_public_key(pub_pem)
    raw = json.dumps(payload, ensure_ascii=False, separators=(',',':')).encode('utf-8')
    zipped = gzip.compress(raw, compresslevel=9, mtime=0)
    aes_key=secrets.token_bytes(32)
    iv=secrets.token_bytes(12)
    box = AESGCM(aes_key).encrypt(iv, zipped, None)
    wrapped = pub.encrypt(aes_key,padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None))
    # A public RSA key fingerprint identifies which recovery key can open this package.
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    kid=hashlib.sha256(pub.public_bytes(Encoding.DER,PublicFormat.SubjectPublicKeyInfo)).hexdigest()[:20]
    b64=lambda b:base64.b64encode(b).decode('ascii')
    return {"format":"ELW1","alg":"RSA-OAEP-SHA256+AES-256-GCM+gzip",
            "keyId":kid,"wrappedKey":b64(wrapped),"iv":b64(iv),"ciphertext":b64(box)}


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--source',required=True)
    ap.add_argument('--public-key',required=True)
    ap.add_argument('--output',required=True)
    ap.add_argument('--report')
    args=ap.parse_args()
    payload=extract(args.source)
    enc=encrypt(payload,args.public_key)
    dst=Path(args.output); dst.parent.mkdir(parents=True,exist_ok=True)
    dst.write_text(json.dumps(enc,ensure_ascii=False,separators=(',',':'))+'\n',encoding='utf-8')
    if args.report:
        Path(args.report).write_text(json.dumps({"counts":payload['counts'],"bytes":dst.stat().st_size,"keyId":enc['keyId']},ensure_ascii=False,indent=2),encoding='utf-8')
    print('EXTRACTED_AND_ENCRYPTED',payload['counts'],'cipher_bytes',dst.stat().st_size)

if __name__=='__main__':main()