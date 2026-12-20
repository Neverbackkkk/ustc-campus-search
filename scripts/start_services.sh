#!/usr/bin/env bash
set -eu
: "${HBASE_HOME:?Set HBASE_HOME to the extracted Apache HBase distribution}"
: "${JAVA_HOME:?Set JAVA_HOME to a compatible JDK}"
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
state="${USTC_HBASE_STATE:-$repo/.runtime/hbase}"
mkdir -p "$state"
export HBASE_CONF_DIR="$state/conf"
mkdir -p "$HBASE_CONF_DIR"
export HBASE_LOG_DIR="$state/logs"
export HBASE_PID_DIR="$state"
mkdir -p "$HBASE_LOG_DIR"
python3 - "$state" "$HBASE_CONF_DIR" <<'PY'
import sys
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree
root = Element('configuration')
state = Path(sys.argv[1]).resolve()
for key, value in {
    'hbase.rootdir': (state / 'store').as_uri(),
    'hbase.zookeeper.property.dataDir': str(state / 'zk'),
    'hbase.zookeeper.quorum': 'localhost',
    'hbase.zookeeper.property.clientPort': '21819',
    'hbase.zookeeper.property.clientPortAddress': '127.0.0.1',
    'hbase.cluster.distributed': 'false',
    'hbase.master.info.bindAddress': '127.0.0.1',
    'hbase.master.info.port': '16010',
    'hbase.regionserver.info.port': '-1',
    'hbase.unsafe.stream.capability.enforce': 'false',
}.items():
    prop = SubElement(root, 'property')
    SubElement(prop, 'name').text = key
    SubElement(prop, 'value').text = value
ElementTree(root).write(Path(sys.argv[2]) / 'hbase-site.xml', encoding='utf-8', xml_declaration=True)
PY
"$HBASE_HOME/bin/hbase-daemon.sh" --config "$HBASE_CONF_DIR" start master
"$HBASE_HOME/bin/hbase-daemon.sh" --config "$HBASE_CONF_DIR" start thrift -b 127.0.0.1 -p "${HBASE_PORT:-9090}"

