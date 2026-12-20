import argparse
import os

from search.engine import build
from storage.hbase_client import HBase

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('probe','import','index','web'))
    parser.add_argument('--mode', choices=('hbase','snapshot'), default='hbase')
    parser.add_argument('--port', type=int, default=5085)
    args = parser.parse_args()
    if args.action == 'probe':
        HBase().status()
    elif args.action == 'import':
        HBase().import_corpus()
    elif args.action == 'index':
        build(args.mode)
    else:
        from web.app import create_app
        create_app(args.mode).run(host='127.0.0.1', port=args.port)

if __name__ == '__main__':
    main()

