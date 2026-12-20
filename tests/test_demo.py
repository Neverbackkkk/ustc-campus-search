from search.engine import build
from web.app import create_app


def test_search():
    build('snapshot')
    client = create_app('snapshot').test_client()
    assert client.get('/').status_code == 200
    for query, title in [('学生医疗报销', '医保手册'), ('校园网络使用', '校园网络'), ('数学培养方案', '数学学科')]:
        res = client.get('/api/search', query_string={'q': query})
        assert res.status_code == 200
        assert title in res.get_json()['items'][0]['title']
    res = client.get('/api/search', query_string={'q': '培养方案', 'kind': 'pdf'})
    assert res.get_json()['total'] > 0
    assert all(row['file_type'] == 'pdf' for row in res.get_json()['items'])
