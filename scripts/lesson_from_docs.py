#!/usr/bin/env python3
"""Fail-closed Google Docs -> one English Learning Web lesson conversion.

Input must be Google Docs text paragraphs (not the original browser HTML).
Only synthetic tests belong in the repository; never log or commit input text.
"""
from __future__ import annotations
from datetime import date
from html import escape
import re

DATE = re.compile(r'^학습일:\s*(20\d{2}-\d{2}-\d{2})(?:\b|\s)')
VOCAB = re.compile(r'^\d{2}\.\s+(.+?)\s+—\s+(.+?)\s*\|\s*Easy English:\s*(.+?)\s*\|\s*Similar:\s*(.+?)\s*\|\s*Example:\s*(.+)$')
EXP = re.compile(r'^응용\s+(\d{2})\s*\|\s*유형:\s*(.+?)\s*\|\s*한국어:\s*(.+?)\s*\|\s*영어:\s*(.+?)\s*\|\s*패턴:\s*(.+)$')
QUIZ = re.compile(r'^•\s*Quiz\s+(\d+)\s*\(KO\):\s*(.+?)\s*/\s*Suggested answer:\s*(.+)$')
SINGLE = re.compile(r'^발화\s+\d{2}\s*\|')

def html(s):
    return escape(s, quote=True)

def lines_from_doc_json(document):
    """Flatten Docs API `body.content` or Docs API `tabs` without dropping split runs."""
    result=[]
    def scan(elements):
        for el in elements:
            if 'paragraph' in el:
                fragments=[]
                for piece in el['paragraph'].get('elements',[]):
                    if 'textRun' in piece: fragments.append(piece['textRun'].get('content',''))
                text=''.join(fragments)
                result.extend(p.strip() for p in text.splitlines() if p.strip())
            if 'table' in el:
                for row in el['table'].get('tableRows',[]):
                    for cell in row.get('tableCells',[]): scan(cell.get('content',[]))
    if 'tabs' in document:
        def walk(tabs):
            for tab in tabs:
                body=tab.get('documentTab',{}).get('body',{})
                scan(body.get('content',[]))
                walk(tab.get('childTabs',[]))
        walk(document['tabs'])
    else: scan(document.get('body',{}).get('content',[]))
    return result

def _after_label(lines, prefix):
    for line in lines:
        if line.startswith(prefix): return line[len(prefix):].strip()
    raise ValueError('Missing required labeled section')

def _range(lines, start, end):
    try: i=next(i for i,x in enumerate(lines) if start(x))
    except StopIteration as exc: raise ValueError('Missing required section') from exc
    try: j=next(j for j in range(i+1,len(lines)) if end(lines[j]))
    except StopIteration as exc: raise ValueError('Missing section end') from exc
    return lines[i+1:j]

def _line_after_heading(lines, term):
    section=_range(lines,lambda x:x.startswith(term+'. '),lambda x:bool(re.match(r'^\d+\. ',x)))
    if len(section)!=1 or not section[0].strip():
        raise ValueError('Source text section must contain exactly one paragraph')
    return section[0].strip()

def _pair_line(label,value,spoken=False):
    tag='en' if spoken else 'ko'
    speak='<button type="button" class="speak" aria-label="영어 듣기">▶ 듣기</button>' if spoken else ''
    p_class=' class="said"' if spoken else ''
    return f'<div class="sentence"><div class="sentence-title"><small>{html(label)}</small>{speak}</div><p lang="{tag}"{p_class}>{html(value)}</p></div>'

def convert_doc(paragraphs,document_id,doc_name):
    lines=[str(v).strip() for v in paragraphs if str(v).strip()]
    if not re.fullmatch(r'[-A-Za-z_0-9]{20,150}',document_id): raise ValueError('Invalid Google document identity')
    # Restrict sync to the canonical user's English-record folder naming.
    filename_date=re.match(r'^(20\d{2}-\d{2}-\d{2})_영어작문_',doc_name)
    if not filename_date: raise ValueError('Unsupported filename (not a daily English writing record)')
    dates=[DATE.match(x).group(1) for x in lines if DATE.match(x)]
    if len(dates)!=1 or dates[0]!=filename_date.group(1):raise ValueError('Lesson date/title disagreement')
    try: date.fromisoformat(dates[0])
    except ValueError as exc:raise ValueError('Invalid calendar date') from exc
    if len([x for x in lines if SINGLE.match(x)])!=1:raise ValueError('Dialogue/multi-turn format requires manual review')
    ko=_line_after_heading(lines,'1')
    draft=_line_after_heading(lines,'2')
    # Take whole-utterance correction, not the first sentence-level correction.
    utterance=_range(lines,lambda x:x.startswith('3. '),lambda x:x.startswith('4. '))
    corrected=_after_label(utterance,'교정본: ')
    native=_after_label(utterance,'원어민 회화체: ')
    if not all((ko,draft,corrected,native)):raise ValueError('Empty writing sentence')
    title=next((x.split('|',1)[1].strip() for x in lines if x.startswith('영어 학습 기록 | ') and '|' in x),doc_name)
    if not (1<=len(title)<=160):raise ValueError('Invalid lesson title')
    section4=_range(lines,lambda x:x.startswith('4. '),lambda x:x.startswith('5. '))
    starts=[i for i,x in enumerate(section4) if re.fullmatch(r'문장\s+\d{2}',x)]
    if not starts or starts!=sorted(starts):raise ValueError('Missing line-by-line correction sections')
    blocks=[]
    for i,start in enumerate(starts):
        group=section4[start+1:starts[i+1] if i+1<len(starts) else len(section4)]
        try:
            items=[_after_label(group,x) for x in ('한글 의도: ','영어 초안: ','교정본: ','원어민 회화체: ','교정 포인트: ')]
        except ValueError as exc:raise ValueError('Incomplete line-by-line correction') from exc
        if not all(items):raise ValueError('Empty line-by-line correction')
        blocks.append(items)
    section7=_range(lines,lambda x:x.startswith('7. '),lambda x:x.startswith('8. '))
    vocab=[VOCAB.match(x) for x in section7 if VOCAB.match(x)]
    section8=_range(lines,lambda x:x.startswith('8. '),lambda x:x.startswith('9. '))
    expansions=[EXP.match(x) for x in section8 if x.startswith('응용 ')]
    section10=lines[next((i for i,x in enumerate(lines) if x.startswith('10. ')),len(lines)):]
    quiz=[QUIZ.match(x) for x in section10 if x.startswith('• Quiz')]
    if len(vocab)!=10 or len(expansions)!=12 or len(quiz)!=4 or any(x is None for x in expansions+quiz):
        raise ValueError(f'Incomplete learning record: vocab={len(vocab)}, expansion={len(expansions)}, quiz={len(quiz)}')
    if [int(v.group(1)) for v in expansions]!=list(range(1,13)) or [int(q.group(1)) for q in quiz]!=list(range(1,5)):
        raise ValueError('Non-sequential practice questions')
    tabs={}
    tabs['sentences']='<div class="turn">'+''.join([
        _pair_line('사용자 한글 원문',ko),_pair_line('사용자 영어 초안',draft),
        _pair_line('Corrected · 교정본',corrected,True),_pair_line('Native-style · 원어민 회화체',native,True)
    ])+'</div>'
    for i,(line_ko,line_draft,line_corr,line_native,note) in enumerate(blocks,1):
        tabs['sentences']+=(f'<details class="line-review"><summary>문장 {i} · {html(line_ko)}</summary>'
           +_pair_line('한글 의도',line_ko)+_pair_line('내 영어 초안',line_draft)
           +_pair_line('Corrected',line_corr,True)+_pair_line('Native',line_native,True)
           +f'<p class="hint">{html(note)}</p></details>')
    tabs['vocab']=''.join(f'<div class="vitem"><h3>{i}. {html(v.group(1))}</h3><p>{html(v.group(2))}</p><p class="hint">Easy English: {html(v.group(3))} · Similar: {html(v.group(4))}</p>{_pair_line("예문",v.group(5),True)}</div>' for i,v in enumerate(vocab,1))
    tabs['expansion']=''.join(f'<details class="quiz expansion-row"><summary>{i}. {html(x.group(3))}</summary>{_pair_line("영어 정답",x.group(4),True)}<p class="hint">패턴: {html(x.group(5))} · {html(x.group(2))}</p></details>' for i,x in enumerate(expansions,1))
    tabs['quiz']=''.join(f'<details class="quiz"><summary>Q{i}. {html(x.group(2))}</summary>{_pair_line("예시 정답",x.group(3),True)}</details>' for i,x in enumerate(quiz,1))
    cards=[{'id':f'{document_id}:writing:1','type':'writing','q':ko,'a':corrected,'extra':native}]
    cards.extend({'id':f'{document_id}:expansion:{i}','type':'expansion','q':x.group(3),'a':x.group(4)} for i,x in enumerate(expansions,1))
    cards.extend({'id':f'{document_id}:quiz:{i}','type':'quiz','q':x.group(2),'a':x.group(3)} for i,x in enumerate(quiz,1))
    lesson={'id':document_id,'date':dates[0],'title':title,
        'doc':f'https://docs.google.com/document/d/{document_id}/edit','tabs':tabs,'cards':cards}
    from add_lesson import validate_lesson
    return validate_lesson(lesson)