import json
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parent
SETTINGS = yaml.safe_load((ROOT / 'config/settings.yaml').read_text(encoding='utf-8'))
CORPUS = ROOT / 'data/processed/documents.jsonl'
RESULTS = ROOT / 'results'

def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix('.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=None), encoding='utf-8')
    temp.replace(path)

def documents():
    if CORPUS.exists():
        with CORPUS.open(encoding='utf-8') as stream:
            yield from (json.loads(line) for line in stream if line.strip())

