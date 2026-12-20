import os
import re
from contextlib import contextmanager
from time import perf_counter

import happybase

from project import SETTINGS, RESULTS, documents, write_json

META = ('title','source_name','source_category','page_url','file_url','file_type',
        'publish_date','crawl_time','content_hash','file_size')
COLUMNS = {**{name: ('meta:' + name).encode() for name in META},
           'content': b'body:text', 'parse_status': b'body:parse_status'}

def decode(key, raw):
    data = {name: raw.get(column, b'').decode('utf-8') for name, column in COLUMNS.items()}
    data['file_size'] = int(data['file_size'] or 0)
    return dict(doc_id=key.decode('ascii'), **data)

class HBase:
    label = 'HBase'

    def __init__(self):
        conf = SETTINGS['hbase']
        self.options = dict(host=os.environ.get('HBASE_HOST', conf['host']),
                            port=int(os.environ.get('HBASE_PORT', conf['port'])), timeout=7000)
        self.name = os.environ.get('HBASE_TABLE', conf['table'])
        if not re.fullmatch(r'[\w.-]+', self.name, flags=re.ASCII):
            raise ValueError('invalid HBase table name')

    @contextmanager
    def connection(self):
        conn = happybase.Connection(**self.options, autoconnect=False)
        try:
            conn.open()
            yield conn
        finally:
            conn.close()

    def all(self):
        with self.connection() as conn:
            for key, raw in conn.table(self.name).scan(batch_size=50):
                yield decode(key, raw)

    def read(self, ids):
        if not ids:
            return {}
        with self.connection() as conn:
            rows = conn.table(self.name).rows([key.encode('ascii') for key in ids])
            return {key.decode('ascii'): decode(key, raw) for key, raw in rows}

    def status(self):
        with self.connection() as conn:
            print('tables:', [t.decode() for t in conn.tables()])

    def import_corpus(self):
        expected = list(documents())
        if not expected:
            raise ValueError('the collected corpus is empty')
        start = perf_counter()
        with self.connection() as conn:
            created = self.name.encode() not in conn.tables()
            if created:
                conn.create_table(self.name, {'meta': dict(max_versions=1), 'body': dict(max_versions=1)})
            table = conn.table(self.name)
            with table.batch(batch_size=50) as batch:
                for doc in expected:
                    batch.put(doc['doc_id'].encode(), {
                        column: str(doc.get(name, '')).encode('utf-8') for name, column in COLUMNS.items()
                    })
        write_ms = (perf_counter() - start) * 1000
        start = perf_counter()
        actual = {d['doc_id']: d for d in self.all()}
        scan_ms = (perf_counter() - start) * 1000
        mismatches = sum(actual.get(d['doc_id']) != d for d in expected)
        report = dict(table=self.name, created=created, written=len(expected), rows=len(actual),
                      verified=len(expected)-mismatches, mismatches=mismatches, write_ms=write_ms, scan_ms=scan_ms)
        write_json(RESULTS / 'hbase_verification.json', report)
        print(report)
        if mismatches or len(actual)!=len(expected):
            raise RuntimeError('HBase round trip mismatch or stale rows. Use a new HBASE_TABLE and repeat.')

