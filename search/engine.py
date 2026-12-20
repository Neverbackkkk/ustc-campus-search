import logging
import math
import re
import unicodedata
from collections import Counter, defaultdict
from time import perf_counter

import jieba

from project import ROOT, RESULTS, SETTINGS, documents, write_json
from storage.hbase_client import HBase
import json

jieba.setLogLevel(logging.WARNING)
for word in ('培养方案','研究生招生','学籍管理','国家奖学金','转专业','教务处'):
    jieba.add_word(word)
STOP = set('的 了 和 与 及 在 有 为 以 对 于 是 或 被 并 按 将 已 由 可'.split())
CHAR = re.compile(r'[\w\u3400-\u9fff]+', re.UNICODE)
CONF = SETTINGS['search']
METHODS = ('match','bm25','weighted','enhanced')
PARTS={'国家奖学金':('国家','奖学金'),'培养方案':('培养','方案'),
       '研究生招生':('研究生','招生'),'学籍管理':('学籍','管理'),
       '本科生':('学生',),'大学生':('学生',),'研究生':('学生',),
       '医疗保险':('医疗','医保','保险'),'医保':('医疗',),'境外':('出国',),
       '出境':('出国',),'留学':('出国',),'公寓':('住宿',),'国际交流':('交流',)}
DOMAIN=('培养','奖学金','招生','研究生','培养方案','学籍管理','财务','报销','毕业设计','交流','请假','转专业','课程','考试','医疗','选课','住宿','招生简章','学生')
def indexed_tokens(text):
    words=tokens(text)
    for word in list(words):
        words.extend(PARTS.get(word,()))
    for term in DOMAIN:
        if term in text and term not in words:
            words.extend([term]*text.count(term))
    return words


def tokens(text):
    return [word for word in jieba.cut(unicodedata.normalize('NFKC', text).lower(), HMM=False)
            if word not in STOP and CHAR.fullmatch(word)]

class Snapshot:
    label = '本地数据'

    def __init__(self):
        self.rows = {d['doc_id']: d for d in documents()}

    def all(self):
        return iter(self.rows.values())

    def read(self, ids):
        return {key:self.rows[key] for key in ids if key in self.rows}

def backend(mode):
    return HBase() if mode == 'hbase' else Snapshot()

def build(mode):
    start = perf_counter()
    store = backend(mode)
    postings = [defaultdict(dict), defaultdict(dict)]
    meta = {}
    sums = [0,0]
    for doc in store.all():
        key = doc['doc_id']
        lengths = []
        for i, field in enumerate(('title','content')):
            counts = Counter(indexed_tokens(doc[field]))
            length = counts.total()
            lengths.append(length)
            sums[i] += length
            for term, count in counts.items():
                postings[i][term][key] = count
        meta[key] = [*lengths, doc['source_name'], doc['file_type'], doc['title'], doc['content_hash']]
    if not meta:
        raise ValueError('cannot build an index over an empty corpus')
    path = ROOT / f'data/index/{mode}.json'
    index = dict(version=2, mode=mode, postings=postings, meta=meta, avg=[v/len(meta) for v in sums])
    write_json(path, index)
    report = dict(mode=mode, count=len(meta), terms=len(set(postings[0]) | set(postings[1])),
                  bytes=path.stat().st_size, build_ms=(perf_counter()-start)*1000, source=store.label)
    write_json(RESULTS / f'index_{mode}.json', report)
    print(report)

class Engine:
    def __init__(self, mode):
        self.store = backend(mode)
        index = json.loads((ROOT / f'data/index/{mode}.json').read_text(encoding='utf-8'))
        if index['version'] != 2 or index['mode'] != mode:
            raise ValueError('index version or source mismatch')
        self.postings, self.meta, self.avg = index['postings'], index['meta'], index['avg']
        self.sources = sorted({r[2] for r in self.meta.values()})
        self.types = sorted({r[3] for r in self.meta.values()})

    def rank(self, query, method='enhanced', source='', kind='', title_weight=None):
        if method not in METHODS:
            raise ValueError('unknown method')
        scores = defaultdict(float)
        n = len(self.meta)
        terms=tuple(dict.fromkeys(tokens(query)))
        matched_terms=defaultdict(set)
        for term in terms:
            matched = set()
            for field, postings in enumerate(self.postings):
                rows = postings.get(term, {})
                if method == 'enhanced':
                    for key in rows:
                        matched_terms[key].add(term)
                if method == 'match':
                    matched.update(rows)
                    continue
                idf = math.log1p((n-len(rows)+.5)/(len(rows)+.5))
                tw=CONF['title_weight'] if title_weight is None else title_weight
                weight = tw if field==0 and method in ('weighted','enhanced') else 1.0
                k1, b = CONF['k1'], CONF['b']
                for key, tf in rows.items():
                    norm = 1-b + b*self.meta[key][field]/(self.avg[field] or 1)
                    scores[key] += weight*idf*tf*(k1+1)/(tf+k1*norm)
            for key in matched:
                scores[key] += 1
        if method=='enhanced' and terms:
            phrase=''.join(terms)
            for key in scores:
                _,_,site,fmt,title,_=self.meta[key]
                title=''.join(title.lower().split())
                school=site.removeprefix('中科大')
                school_match=len(school)>=3 and school in query
                covered=matched_terms[key] | {t for t in terms if t in school}
                coverage=len(covered)/len(terms)
                exact=phrase in title
                adjacent=sum(1 for a,b in zip(terms,terms[1:]) if a+b in title)
                wants_form=any(t in query for t in ('表格','申请表','证明','模板','下载','表单'))
                score=scores[key]*(0.18+0.82*coverage**2)
                if '培养方案' in terms and '培养方案' in title:
                    score+=4+5*any(t in title for t in terms if t not in ('学院','科学','培养方案','研究生','本科生'))
                generic={'的','管理','规定','使用','学生','研究生','本科生','科学','学院'}
                topical=[t for t in terms if t not in generic]
                title_ratio=sum(t in title or key in self.postings[0].get(t,{}) for t in topical)/max(1,len(topical))
                score+=6*exact+4*adjacent+4*school_match+8*title_ratio
                if not any(k in query for k in ('公示','候选','名单','结果')) and re.search('公示|名单|候选人',title):
                    score*=.55
                score+=2*(wants_form and fmt!='html' and coverage>=.66)
                if not any(w in query for w in ('分享会','交流会','新闻','报道')) and re.search('分享会|交流会|新闻报道',title) and len(terms)>1:
                    score*=.75
                scores[key]=score
        return sorted(((key, value) for key,value in scores.items()
                       if (not source or self.meta[key][2] == source)
                       and (not kind or self.meta[key][3] == kind)), key=lambda r: (-r[1], r[0]))

    def search(self, query, page=1, source='', kind='', method='enhanced'):
        start = perf_counter()
        hits = self.rank(query, method, source, kind)
        size = CONF['page_size']
        batch = hits[(page-1)*size:page*size]
        ranked=perf_counter()
        rows = self.store.read([key for key,_ in batch])
        fetched=perf_counter()
        if len(rows) != len(batch) or any(d['content_hash']!=self.meta[k][5] or d['title']!=self.meta[k][4] for k,d in rows.items()):
            raise ValueError('index and stored rows are out of sync, rebuild index')
        output = []
        terms = tuple(dict.fromkeys(tokens(query)))
        for key, score in batch:
            d = rows[key].copy()
            content = d.pop('content')
            matches = [pos for word in terms if (pos := content.lower().find(word)) >= 0]
            offset = max(0, min(matches, default=0)-42)
            excerpt = ('…' if offset else '') + content[offset:offset+160]
            if offset + 160 < len(content):
                excerpt += '…'
            missing=[t for t in terms if t not in d['source_name'] and not any(key in field.get(t,{}) for field in self.postings)]
            output.append(dict(d, score=round(score, 6), snippet=excerpt, missing=missing))
        return dict(total=len(hits), page=page, pages=math.ceil(len(hits)/size),
                    rank_ms=round((ranked-start)*1000,3), read_ms=round((fetched-ranked)*1000,3),
                    elapsed_ms=round((perf_counter()-start)*1000,3), items=output)

