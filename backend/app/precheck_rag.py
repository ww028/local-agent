"""Small in-memory cosine index for the precheck lab's versioned rule document."""

import asyncio
import math
import re
from pathlib import Path

import httpx

SOURCE = Path(__file__).with_name('precheck-rules.md')
MODEL = 'bge-m3'
URL = 'http://127.0.0.1:11434/api/embed'
EVENTS = {'campus': '校园交流会', 'community': '社区志愿活动', 'lecture': '公开讲座'}
FIELDS = ('申请人姓名', '联系人邮箱')
QUERIES = ('报名材料是否必须填写申请人本人姓名或名字', '报名材料是否必须提供联系人的邮箱或电子邮件地址')
MARKER = re.compile(r'<!-- ([RP][0-9]+) \| (campus|community|lecture) \| (all|student|staff) \| (申请人姓名|联系人邮箱|info) \| (required|optional|note) -->')


def split(text):
    paragraphs = []
    lines = text.splitlines()
    for number, marker in enumerate(lines, 1):
        if not marker.startswith('<!--'):
            continue
        match = MARKER.fullmatch(marker)
        if not match:
            raise ValueError(f'invalid rule marker at line {number}')
        key, event, scope, field, kind = match.groups()
        if (field == 'info') != (kind == 'note') or (key.startswith('P')) != (kind == 'note'):
            raise ValueError(f'inconsistent metadata at line {number}')
        end = number
        while end < len(lines) and lines[end].strip() and not lines[end].startswith(('#', '<!--')):
            end += 1
        if end == number or any(row['id'] == key for row in paragraphs):
            raise ValueError(f'empty or duplicate paragraph {key}')
        paragraphs.append(dict(id=key, event=event, scope=scope, field=field, kind=kind,
                               start_line=number + 1, end_line=end, text='\n'.join(lines[number:end])))
    if not paragraphs:
        raise ValueError('empty rules document')
    return paragraphs


async def embed(http, texts):
    response = await http.post(URL, json={'model': MODEL, 'input': texts, 'truncate': False})
    response.raise_for_status()
    vectors = response.json().get('embeddings')
    if not isinstance(vectors, list) or len(vectors) != len(texts):
        raise ValueError('invalid embedding response')
    return vectors


def unit(vector):
    norm = math.sqrt(sum(x*x for x in vector))
    if not norm or not math.isfinite(norm):
        raise ValueError('invalid embedding norm')
    return tuple(x/norm for x in vector)


def rank(paragraphs, vectors, queries, event, applicant, top_k=3):
    eligible = [(row, vec) for row, vec in zip(paragraphs, vectors, strict=True)
                if row['event'] == event and row['scope'] in ('all', applicant)]
    hits = []
    evidence = {}
    for field, query in zip(FIELDS, queries, strict=True):
        items = sorted(((sum(a*b for a, b in zip(query, vec, strict=True)), row) for row, vec in eligible),
                       key=lambda scored: (-scored[0], scored[1]['id']))[:top_k]
        hits.append({'field': field, 'ids': [row['id'] for _, row in items]})
        for score, row in items:
            if row['field'] == field and row['kind'] != 'note':
                evidence[row['id']] = {**row, 'score': round(score, 4)}
    # In this bounded corpus, metadata can detect incomplete evidence without
    # treating absence from the top-K as proof of absence or of no conflict.
    incomplete = {row['field'] for row, _ in eligible
                  if row['kind'] != 'note' and row['id'] not in evidence}
    return list(evidence.values()), hits, incomplete


class RuleIndex:
    def __init__(self):
        self._lock = asyncio.Lock()
        self._data = None

    async def search(self, http: httpx.AsyncClient, event, applicant):
        async with self._lock:
            if self._data is None:
                paragraphs = split(SOURCE.read_text(encoding='utf-8'))
                vectors = await embed(http, [row['text'] for row in paragraphs] + list(QUERIES))
                normalized = [unit(vec) for vec in vectors]
                self._data = paragraphs, normalized[:-len(QUERIES)], normalized[-len(QUERIES):]
        return rank(*self._data, event, applicant)
