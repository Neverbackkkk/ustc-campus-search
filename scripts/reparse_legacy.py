import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import yaml

from crawler.crawler import Site, WORK, aggregate
from parser.extract import clean
from project import ROOT

def retry(classpath, java, stage=False):
    sites = yaml.safe_load((ROOT/'config/websites.yaml').read_text(encoding='utf-8'))
    candidates = []
    for spec in sites:
        site = Site(spec, budget=0)
        links = {}
        for event in site.done.values():
            for link,label,_,stamp in event.get('links',[]):
                links.setdefault(link, (label,event['url'],stamp))
        for url,event in site.done.items():
            cache = WORK / (event.get('raw_hash','')+'.doc')
            if (event['status'],event.get('file_type'),event.get('downloaded')) == ('parse_failed','doc',True) and cache.is_file():
                candidates.append((site,url,event,cache,links.get(url, ('','',''))))
    if not candidates:
        print('No failed legacy DOC with local cache.')
        return
    with tempfile.TemporaryDirectory() as scratch:
        path = Path(scratch)
        manifest = path/'files.tsv'
        unique = {item[2]['raw_hash']:item[3] for item in candidates}
        manifest.write_text(''.join(f'{key}\t{file}\n' for key,file in unique.items()),encoding='utf-8')
        subprocess.run([java,'-Xmx768m','--class-path',classpath,str(ROOT/'scripts/LegacyDocExtractor.java'),
                        str(manifest),str(path)],check=True,timeout=180)
        done = {'ok':0,'failed':0}
        for site,url,event,cache,(label,parent,stamp) in candidates:
            result = path/(event['raw_hash']+'.txt')
            body = clean(result.read_text(encoding='utf-8')) if result.exists() else ''
            if len(body) < 20:
                reason = path/(event['raw_hash']+'.error')
                error = reason.read_text(encoding='utf-8')[:300] if reason.exists() else 'too little text'
                site.record(url,'parse_failed',file_type='doc',raw_hash=event['raw_hash'],
                            downloaded=True, reason=error, parser='Apache POI HWPF')
                done['failed'] += 1
                continue
            title = label or unquote(Path(urlsplit(url).path).name)
            site.save(url,title,body,stamp,'doc',cache.read_bytes(),parent,[],
                      fetched_at=event.get('time'), parser_name='Apache POI HWPF')
            done['ok'] += 1
    print(dict(attempts=len(candidates),**done))
    if not stage:
        aggregate(sites)

if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--classpath',required=True,help='POI jars, e.g. .runtime/poi/*')
    java_home=os.environ.get('JAVA_HOME')
    parser.add_argument('--java',default=str(Path(java_home)/'bin'/('java.exe' if os.name=='nt' else 'java')) if java_home else 'java')
    parser.add_argument('--stage-only',action='store_true')
    args=parser.parse_args()
    retry(args.classpath,args.java,args.stage_only)

