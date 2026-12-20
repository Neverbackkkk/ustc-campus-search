import io
import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

import pymupdf
from bs4 import BeautifulSoup
from docx import Document

ARTICLE = '.wp_articlecontent,.v_news_content,#vsb_content,.article-content,.article_body,.ArticleContent,.article-content-wrap,.content_article,.articleText,.article_content,article'
DATE = re.compile(r'(?<!\d)(20\d{2})[-./年](\d{1,2})[-./月](\d{1,2})(?:日)?(?!\d)')

def clean(text):
    text = unicodedata.normalize('NFKC', text)
    return re.sub(r'\s+', ' ', re.sub(r'[\x00-\x08\x0b-\x1f\u200b\ufeff]', '', text)).strip()

def published(text):
    match = DATE.search(text)
    if match:
        try:
            return date(*(int(x) for x in match.groups())).isoformat()
        except ValueError:
            pass
    return ''

def parse_html(soup: BeautifulSoup):
    body = soup.select_one(ARTICLE)
    if body is None:
        return None
    title_node = (soup.select_one('.arti_title,.wp_article_title,.article-title,.Article_Title,.atricle_title,.arti-title')
                  or body.select_one('h1') or soup.select_one('h1') or soup.title or body.select_one('h2'))
    title = clean(title_node.get_text(' ', strip=True)) if title_node else ''
    metadata = soup.select_one('time,.arti_update,.wp_article_time,.publish_time,.article-info,.arti_metas,.article-meta,.info')
    timestamp = published((metadata.get('datetime') or metadata.get_text(' ', strip=True))) if metadata else ''
    for item in body.select('script,style,nav,footer,.wp_paging'):
        item.decompose()
    return title, clean(body.get_text(' ', strip=True)), timestamp

def parse_file(kind, raw):
    if kind == 'pdf':
        with pymupdf.open(stream=raw, filetype='pdf') as pdf:
            if pdf.needs_pass:
                raise ValueError('encrypted PDF')
            if len(pdf) > 400:
                raise ValueError('PDF exceeds 400 pages')
            return clean(' '.join(page.get_text() for page in pdf))
    if kind == 'docx':
        import zipfile
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            if sum(i.file_size for i in archive.infolist()) > 40 * 1024**2:
                raise ValueError('DOCX decompressed size exceeds 40 MiB')
        doc = Document(io.BytesIO(raw))
        cells = (cell.text for table in doc.tables for row in table.rows for cell in row.cells)
        return clean(' '.join([*(p.text for p in doc.paragraphs), *cells]))
    if kind == 'doc' and shutil.which('antiword'):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'file.doc'
            path.write_bytes(raw)
            return clean(subprocess.check_output(['antiword', '-m', 'UTF-8.txt', str(path)], timeout=15).decode('utf-8', errors='replace'))
    raise ValueError('legacy .doc requires antiword')

