import os
import re

from flask import Flask, abort, jsonify, render_template, request

from search.engine import Engine

def create_app(mode=None):
    app = Flask(__name__)
    mode = mode or os.environ.get('USTC_MODE', 'hbase')
    if mode not in ('hbase','snapshot'):
        raise ValueError('choose hbase or snapshot')
    engine = Engine(mode)

    def params():
        q = request.args.get('q','').strip()
        try:
            page = int(request.args.get('page','1'))
        except ValueError:
            abort(400, '页码应为正整数')
        if not 1 <= page <= 10000 or len(q) > 120:
            abort(400, '页码或关键词长度超出限制')
        source, kind = request.args.get('source',''), request.args.get('kind','')
        if (source and source not in engine.sources) or (kind and kind not in engine.types):
            abort(400, '未知来源或文件类型')
        return q, page, source, kind

    def reply(q, page, source, kind):
        try:
            return engine.search(q, page, source, kind)
        except Exception:
            app.logger.exception('search failed')
            abort(503, '搜索暂不可用，请检查数据服务或重建索引')

    @app.get('/')
    def home():
        q, page, source, kind = params()
        result = reply(q, page, source, kind) if q else None
        return render_template('index.html', q=q, result=result, sources=engine.sources,
                               types=engine.types, source=source, kind=kind,
                               mode=engine.store.label)

    @app.get('/api/search')
    def api_search():
        return jsonify(reply(*params()))

    @app.get('/api/document/<key>')
    def document(key):
        if not re.fullmatch(r'[a-f0-9]{64}', key):
            abort(404)
        try:
            row = engine.store.read([key]).get(key)
        except Exception:
            app.logger.exception('document lookup failed')
            abort(503, '文档暂不可用')
        if row is None:
            abort(404)
        return jsonify(row)

    @app.get('/api/statistics')
    def statistics():
        return jsonify(documents=len(engine.meta), mode=engine.store.label,
                       sources={s:sum(v[2]==s for v in engine.meta.values()) for s in engine.sources},
                       types={t:sum(v[3]==t for v in engine.meta.values()) for t in engine.types})

    @app.errorhandler(400)
    @app.errorhandler(404)
    @app.errorhandler(503)
    def error(err):
        if request.path.startswith('/api/'):
            return jsonify(error=err.description), err.code
        return render_template('error.html', message=err.description, code=err.code), err.code
    return app

