import argparse
import os
from pathlib import Path
from xml.etree.ElementTree import Element, SubElement, ElementTree

def config(state, port):
    path = state / 'conf'
    path.mkdir(parents=True,exist_ok=True)
    data = {
        'hbase.rootdir': (state / 'store').as_uri(),
        'hbase.zookeeper.property.dataDir': str(state / 'zk'),
        'hbase.zookeeper.quorum': 'localhost',
        'hbase.zookeeper.property.clientPort': str(port),
        'hbase.zookeeper.property.clientPortAddress': '127.0.0.1',
        'hbase.cluster.distributed': 'false',
        'hbase.master.hostname': 'localhost',
        'hbase.regionserver.hostname': 'localhost',
        'hbase.master.port': '16000',
        'hbase.regionserver.port': '16020',
        'hbase.master.info.bindAddress': '127.0.0.1',
        'hbase.master.info.port': '-1',
        'hbase.regionserver.info.port': '-1',
        'hbase.thrift.info.port': '-1',
        'hbase.unsafe.stream.capability.enforce': 'false',
        'hbase.regionserver.wal.provider': 'filesystem',
    }
    root = Element('configuration')
    for k,v in data.items():
        prop = SubElement(root,'property')
        SubElement(prop,'name').text = k
        SubElement(prop,'value').text = v
    ElementTree(root).write(path / 'hbase-site.xml', encoding='utf-8', xml_declaration=True)
    if os.name == 'nt':
        (path/'core-site.xml').write_text(
            '<configuration><property><name>fs.file.impl</name>'
            '<value>local.ustc.WindowsLocalFileSystem</value></property></configuration>',
            encoding='utf-8')
    (path/'log4j.properties').write_text(
        'log4j.rootLogger=INFO,stdout\n'
        'log4j.appender.stdout=org.apache.log4j.ConsoleAppender\n'
        'log4j.appender.stdout.layout=org.apache.log4j.PatternLayout\n'
        'log4j.appender.stdout.layout.ConversionPattern=%d %-5p %c{1}: %m%n\n',
        encoding='utf-8')
    (path/'log4j2.properties').write_text(
        'rootLogger.level=INFO\nrootLogger.appenderRefs=console\nrootLogger.appenderRef.console.ref=console\n'
        'appender.console.type=Console\nappender.console.name=console\nappender.console.layout.type=PatternLayout\n'
        'appender.console.layout.pattern=%d{ISO8601} %-5p %c{1}: %m%n\n',encoding='utf-8')

if __name__ == '__main__':
    cli = argparse.ArgumentParser()
    cli.add_argument('state',type=Path)
    cli.add_argument('--zk-port',type=int,default=21819)
    args=cli.parse_args()
    config(args.state.resolve(),args.zk_port)

