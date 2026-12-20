import argparse
import shutil
import tempfile
import csv
import hashlib
import json
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit, unquote
from urllib.robotparser import RobotFileParser

import requests
import yaml
from bs4 import BeautifulSoup

from parser.quality import sources,polish
from parser.extract import clean, parse_html, parse_file
from project import ROOT, SETTINGS, CORPUS, RESULTS, write_json

AGENT = SETTINGS['agent']
TOPIC = re.compile('下载|资料|通知|公告|制度|规定|指南|办事|政策|表格|招生|培养|教学|奖学金|文件|服务|规章|学生工作|本科生|研究生')
ATTACH = {'.pdf', '.docx', '.doc'}
WORK = ROOT / 'data/raw'

def normalize(url):
    p = urlsplit(url)
    if p.scheme=='http' and p.hostname and p.hostname.endswith('.ustc.edu.cn') and not p.username and not p.password and p.port is None:
        p=p._replace(scheme='https')
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.port not in (None, 443):
        return ''
    return urlunsplit(('https', p.hostname.lower(), p.path or '/', p.query, ''))

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def now():
    return datetime.now(timezone(timedelta(hours=8))).isoformat(timespec='seconds')

class Site:
    def __init__(self, spec, budget):
        self.spec = spec
        self.budget = budget
        self.host = urlsplit(spec['home']).hostname
        self.session = requests.Session()
        self.session.headers['User-Agent'] = AGENT + '/1.0 (USTC course project)'
        self.last = 0
        self.delay = SETTINGS['delay_seconds']
        self.log = ROOT / 'logs' / (self.host + '.jsonl')
        self.done = {}
        self.halt = False
        self.refresh = False
        if self.log.exists():
            for line in self.log.read_text(encoding='utf-8').splitlines():
                event = json.loads(line)
                if event['status'] in ('ok', 'section', 'parse_failed'):
                    self.done[event['url']] = event
        self.robots = RobotFileParser()
        self.robots_state = 'unchecked'

    def record(self, url, status, **extra):
        event = dict(time=now(), source=self.spec['name'], url=url, status=status, **extra)
        with self.log.open('a', encoding='utf-8') as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + '\n')
        if status in ('ok', 'section', 'parse_failed'):
            self.done[url] = event

    def allowed(self, url):
        return bool(url) and urlsplit(url).hostname == self.host and self.robots.can_fetch(AGENT, url)

    def request(self, url, robots=False):
        for retry in range(2):
            if self.halt:
                raise ValueError('site halted after rate limit or service outage')
            time.sleep(max(0, self.delay - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                with self.session.get(url, stream=True, timeout=SETTINGS['timeout_seconds'], allow_redirects=False) as response:
                    code = response.status_code
                    limit = 512000 if robots else SETTINGS['max_bytes']
                    if code in (429, 503):
                        self.halt = True
                    if code != 200:
                        return code, response.headers, b''
                    if int(response.headers.get('Content-Length',0))>limit:
                        raise ValueError('response too large')
                    raw = bytearray()
                    for chunk in response.iter_content(65536):
                        raw.extend(chunk)
                        if len(raw) > limit:
                            raise ValueError('response too large')
                    return code, response.headers, bytes(raw)
            except (requests.Timeout, requests.ConnectionError):
                if retry:
                    raise

    def check_robots(self):
        url = f'https://{self.host}/robots.txt'
        try:
            code, _, raw = self.request(url, robots=True)
            if code == 200 and not raw.lstrip().startswith(b'<'):
                self.robots.parse(raw.decode('utf-8-sig', errors='replace').splitlines())
                self.delay = max(self.delay, self.robots.crawl_delay(AGENT) or 0)
                rate = self.robots.request_rate(AGENT)
                if rate and rate.requests:
                    self.delay = max(self.delay, rate.seconds / rate.requests)
            elif code in (404, 410):
                self.robots.parse([])
            else:
                self.record(url, 'robots_blocked', http=code)
                return False
            self.robots_state = str(code)
            self.record(url, 'robots', http=code, seconds=self.delay)
            return True
        except (requests.RequestException, ValueError) as error:
            self.record(url, 'robots_blocked', reason=str(error))
            return False

    def crawl(self):
        if not self.check_robots():
            return
        pending = [(0, 0, self.spec['home'], '', '', '')]
        pending.extend((0, 0, url, '', '', '') for url in self.spec.get('sections', []))
        queued = {x[2] for x in pending}
        attempted = 0
        while pending and attempted < self.budget and not self.halt:
            pending.sort(key=lambda x: (x[0], x[1]))
            _, depth, url, label, parent, timestamp = pending.pop(0)
            if not self.allowed(url):
                self.record(url, 'excluded', reason='robots or host scope')
                continue
            if url in self.done and not (self.refresh and depth==0 and self.done[url]['status']=='section'):
                event = self.done[url]
                links = event.get('links', [])
            else:
                attempted += 1
                links = self.crawl_one(url, label, parent, timestamp)
            if depth < SETTINGS['max_depth']:
                for target, name, priority, date in links:
                    if target not in queued:
                        queued.add(target)
                        pending.append((priority, depth + 1, target, name, url, date))

    def crawl_one(self, url, label, parent, timestamp):
        try:
            code, headers, raw = self.request(url)
            if code in (301, 302, 303, 307, 308):
                target = normalize(urljoin(url, headers.get('Location', '')))
                links = [(target, label, 0, timestamp)] if self.allowed(target) else []
                self.record(url, 'section', http=code, links=links, redirect_allowed=bool(links))
                return links
            if code != 200:
                self.record(url, 'http_error', http=code)
                return []
            ctype = headers.get('Content-Type', '').lower()
            suffix = Path(unquote(urlsplit(url).path)).suffix.lower()
            ext = suffix[1:] if suffix in ATTACH else ''
            if raw.startswith(b'%PDF-'):
                ext = 'pdf'
            elif not ext and 'wordprocessingml' in ctype:
                ext = 'docx'
            elif not ext and 'application/msword' in ctype:
                ext = 'doc'
            if ext:
                return self.save_attachment(url, label, parent, timestamp, ext, raw)
            if 'html' not in ctype:
                self.record(url, 'skipped_type', http=code, content_type=ctype)
                return []
            soup = BeautifulSoup(raw, 'html.parser')
            if soup.original_encoding in (None, 'windows-1252', 'iso-8859-1'):
                soup = BeautifulSoup(raw.decode('utf-8', 'replace'), 'html.parser')
            links = self.links(soup, url)
            parsed = parse_html(soup)
            if not parsed and self.host in {'catalog.ustc.edu.cn','xsybxt.ustc.edu.cn','gradschool.ustc.edu.cn'}:
                if re.search('/(program/|S_Article|article/)',url):
                    main=soup.select_one('.contimg') or soup.select_one('main,.article-content,.content,.container,.detail,#content,.article') or soup.body
                    heading=soup.select_one('h1') or soup.select_one('h2,h3,.article-title,.title') or soup.title
                    if main and heading:
                        for block in main.select('nav,footer,script,style,header,form,.menu,.navbar'):
                            block.decompose()
                        parsed=clean(heading.get_text(' ',strip=True)),clean(main.get_text(' ',strip=True)),''
            if parsed and '如果下载没有自动开始' in parsed[1]:
                parsed=None
            if parsed:
                title, body, date = parsed
                if title and len(body) >= 35:
                    self.save(url, title, body, date, 'html', raw, '', links)
                    return links
            self.record(url, 'section', http=code, links=links, title=clean(soup.title.get_text()) if soup.title else '')
            return links
        except (requests.RequestException, ValueError) as error:
            self.record(url, 'error', reason=str(error))
            return []

    def links(self, soup, url):
        found = {}
        for a in soup.select('a[href]'):
            name = clean(a.get_text(' ', strip=True) or a.get('title', ''))
            href = a['href'].strip()
            try:
                target = normalize(urljoin(url, href))
            except ValueError:
                continue
            if not target or self.host != urlsplit(target).hostname:
                continue
            if re.search(r'登录|认证|名单公示|拟录取名单|报名系统|成绩名单|通讯录|公示名单|录取名单',name):
                continue
            path = urlsplit(target).path.lower()
            if self.host=='xsybxt.ustc.edu.cn' and not (path=='/s_article' or Path(path).suffix in ATTACH):
                continue
            file = Path(path).suffix in ATTACH or '/download' in path or '/_upload/article/files/' in path
            article = re.search(r'/page\d*\.htm|/info/\d+/\d+\.htm', path)
            if path.endswith(('.xls','.xlsx','.ppt','.pptx','.zip','.rar','.jpg','.png','.mp4')):
                continue
            article = article or path.endswith('/page.htm')
            article = article or re.search(r'^/(article/\d+|program/\w+|s_article$)|/c\d+a\d+/page\.psp',path)
            section = TOPIC.search(name) and not re.search('登录|报名|认证|名单公示|拟录取名单', name)
            pagination = bool(re.fullmatch(r'(?:下一页|下页|上一页|上页|[2-9]\d?)[>»<《》]*', name)) and bool(re.search(r'/list\d*\.(?:htm|psp)|/page/\d+|/column/', path))
            if self.host=='www.teach.ustc.edu.cn' and ('attachment_id=' in target or '/attachment/' in path):
                file=True
            if file or article or section or pagination:
                priority = 0 if file else 1 if section and not article else 1 if pagination and re.search('xz|download|zlxz',path) else 3 if pagination else 2
                if re.search('下载|资料|表格', name) and not article:
                    priority = 0
                found[target] = (target, name, priority, '')
        return list(found.values())

    def save_attachment(self, url, label, parent, timestamp, ext, raw):
        raw_hash = digest(raw)
        valid = ((ext == 'pdf' and raw.startswith(b'%PDF-')) or
                 (ext == 'docx' and raw.startswith(b'PK\x03\x04')) or
                 (ext == 'doc' and raw.startswith(bytes.fromhex('d0cf11e0a1b11ae1'))))
        if not valid:
            self.record(url, 'parse_failed', file_type=ext, downloaded=False, reason='unexpected file signature')
            return []
        (WORK / (raw_hash + '.' + ext)).write_bytes(raw)
        try:
            body = parse_file(ext, raw)
            if not body:
                raise ValueError('no extractable text, possibly scanned')
        except Exception as error:
            self.record(url, 'parse_failed', file_type=ext, raw_hash=raw_hash, downloaded=True, reason=str(error))
            return []
        title = label or unquote(Path(urlsplit(url).path).name)
        self.save(url, title, body, timestamp, ext, raw, parent, [])
        return []

    def save(self, url, title, body, date, ext, raw, parent, links, fetched_at=None, parser_name=None):
        key = digest(url.encode())
        picked = body[:400000]
        doc = dict(doc_id=key, title=title[:350], source_name=self.spec['name'],
                   source_category=self.spec['category'], page_url=parent or url,
                   file_url=url if ext != 'html' else '', file_type=ext, publish_date=date,
                   crawl_time=fetched_at or now(), content=picked, content_hash=digest(picked.encode()),
                   file_size=len(raw), parse_status='truncated' if len(picked) < len(body) else 'ok')
        write_json(WORK / (key + '.json'), doc)
        extra = {'parser': parser_name} if parser_name else {}
        self.record(url, 'ok', file_type=ext, raw_hash=digest(raw), links=links, title=title, **extra)

def merge_inputs(cache, corpus):
    paths = sorted(cache.glob('*.json'))
    if not paths:
        if corpus.exists():
            print('No raw records. Existing snapshot and statistics kept unchanged.')
            return
        raise ValueError('No raw records or published snapshot')
    rows = {}
    if corpus.exists():
        with corpus.open(encoding='utf8') as stream:
            for line in stream:
                d = json.loads(line)
                rows[d['doc_id']] = d
    for path in paths:
        d = json.loads(path.read_text(encoding='utf8'))
        if path.stem != d['doc_id']:
            raise ValueError('cache ID mismatch')
        rows[path.stem] = d
    for key in sorted(rows):
        d = rows[key]
        if not d['content'].strip() or digest(d['content'].encode()) != d['content_hash'] or digest((d['file_url'] or d['page_url']).encode()) != key:
            raise ValueError('Invalid document ' + key)
        yield d

def aggregate(sites):
    inputs = list(merge_inputs(WORK, CORPUS))
    if not inputs:
        return
    CORPUS.parent.mkdir(parents=True, exist_ok=True)
    results = {item['name']: Counter() for item in sites}
    catalog = {urlsplit(item['home']).hostname:item for item in sites}
    seen_urls = set()
    seen_content = set()
    events = {}
    for log in sorted((ROOT / 'logs').glob('*.ustc.edu.cn.jsonl')):
        for line in log.read_text(encoding='utf-8').splitlines():
            e = json.loads(line)
            events[e['url']] = e
    for e in events.values():
        count = results[catalog[urlsplit(e['url']).hostname]['name']]
        count[e['status']] += 1
        count['attachments_downloaded'] += e.get('file_type') in ('pdf','docx','doc') and (e['status'] == 'ok' or e.get('downloaded', False))
    refs = sources(events)
    audit = []
    with tempfile.NamedTemporaryFile(dir=CORPUS.parent,delete=False) as f:
        tmp = Path(f.name)
    with tmp.open('w', encoding='utf-8') as out:
        for d in inputs:
            source=catalog[urlsplit(d['file_url'] or d['page_url']).hostname]
            d['source_name'],d['source_category']=source['name'],source['category']
            count = results[d['source_name']]
            old=d['title']
            reason=polish(d,refs)
            if reason:
                count['excluded_quality'] += 1
                audit.append((d['doc_id'],reason,old,''))
                continue
            if d['content_hash'] in seen_content or d['doc_id'] in seen_urls:
                audit.append((d['doc_id'],'duplicate',old,''))
                count['duplicate'] += 1
                continue
            if old != d['title']:
                audit.append((d['doc_id'],'retitled',old,d['title']))
            seen_urls.add(d['doc_id'])
            seen_content.add(d['content_hash'])
            count[d['file_type']] += 1
            out.write(json.dumps(d, ensure_ascii=False) + '\n')
    if not seen_urls:
        raise ValueError('No valid documents. Snapshot retained.')
    if CORPUS.exists():
        backup = ROOT / '.runtime' / 'snapshots' / (digest(CORPUS.read_bytes()) + '.jsonl')
        backup.parent.mkdir(exist_ok=True, parents=True)
        if not backup.exists():
            shutil.copyfile(CORPUS,backup)
    tmp.replace(CORPUS)
    with (RESULTS/'quality_audit.csv').open('w',encoding='utf-8-sig',newline='') as stream:
        writer=csv.writer(stream)
        writer.writerow(['doc_id','decision','previous_title','published_title'])
        writer.writerows(audit)
    keys = ('excluded_quality','robots','robots_blocked','section','ok','parse_failed','http_error','error','excluded','skipped_type','attachments_downloaded','duplicate','html','pdf','doc','docx')
    summary = [dict(source=name, **{key:c[key] for key in keys}) for name,c in results.items()]
    with (RESULTS / 'crawl_statistics.csv').open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=('source', *keys))
        writer.writeheader()
        writer.writerows(summary)
    write_json(RESULTS / 'crawl_summary.json', summary)
    print('raw record events:', len(events), 'unique documents:', len(seen_urls), flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--budget', type=int, default=30, help='new request URLs per site')
    parser.add_argument('--workers', type=int, default=8, help='maximum number of sites crawled in parallel')
    parser.add_argument('--site', nargs='*', help='exact host names')
    parser.add_argument('--refresh-sections',action='store_true')
    parser.add_argument('--stage-only',action='store_true')
    parser.add_argument('--summarize', action='store_true')
    args = parser.parse_args()
    settings = yaml.safe_load((ROOT / 'config/websites.yaml').read_text(encoding='utf-8'))
    WORK.mkdir(parents=True, exist_ok=True)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (ROOT / 'logs').mkdir(parents=True, exist_ok=True)
    selected = [s for s in settings if not args.site or urlsplit(s['home']).hostname in args.site]
    if not args.summarize:
        if not 1 <= args.workers <= 20 or args.budget < 1:
            parser.error('workers must be 1–20 and budget must be positive')
        def run(spec):
            site=Site(spec, args.budget)
            site.refresh=args.refresh_sections
            site.crawl()
            print(site.host, site.robots_state, len(site.done),flush=True)
        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            for _ in pool.map(run, selected):
                pass
    if not args.stage_only:
        aggregate(settings)

if __name__ == '__main__':
    main()

