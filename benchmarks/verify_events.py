"""Independent raw-EPUB check of the narrow Phase 2 proposal rule."""
import argparse
import hashlib
import json
import posixpath
import sqlite3
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile
from lxml import etree

NAMES = ('周恩来','刘少奇','朱德','邓小平','陈云','彭德怀','林彪','华国锋','李雪峰','赫鲁晓夫','胡乔木')


def verify(epub, db):
    sid = hashlib.sha256(Path(epub).read_bytes()).hexdigest()
    expected_entries, expected_events, expected_roles = set(), set(), set()
    eligible = dict(db.execute('SELECT paragraph_id,entry_id FROM entry_paragraph'))
    with ZipFile(epub) as z:
        op = etree.fromstring(z.read('META-INF/container.xml')).xpath('//*[local-name()="rootfile"]')[0].get('full-path')
        package = etree.fromstring(z.read(op))
        manifest = {i.get('id'): i.get('href') for i in package.xpath('//*[local-name()="manifest"]/*')}
        paths = [posixpath.normpath(posixpath.join(posixpath.dirname(op),unquote(manifest[i.get('idref')]))) for i in package.xpath('//*[local-name()="spine"]/*')]
        for path in paths:
            for i,p in enumerate(etree.fromstring(z.read(path)).xpath('//*[local-name()="p"]')):
                pid = f'{sid}:{path}:p{i}'
                if p.get('class')=='calibre5' and p.xpath('.//*[local-name()="span" and @class="kindle-cn-bold"]'):
                    expected_entries.add(pid)
                if pid not in eligible:
                    continue
                text = ''.join(p.itertext())
                for name in NAMES:
                    for verb,tail,kind in [('同','谈话','conversation'),('与','谈话','conversation'),('会见','','meeting'),('接见','','meeting')]:
                        literal = '毛泽东'+verb+name+tail
                        start = text.find(literal)
                        while start>=0:
                            end = start+len(literal)
                            key = (eligible[pid],pid,start,end,kind)
                            expected_events.add((*key,literal))
                            expected_roles.add((*key,start,start+3,'毛泽东','grammatical_subject'))
                            offset = start+3+len(verb)
                            expected_roles.add((*key,offset,offset+len(name),name,'named_counterparty'))
                            start = text.find(literal,start+1)
    actual_entries = {r[0] for r in db.execute('SELECT entry_id FROM candidate_queue')}
    actual_events = set(db.execute("SELECT entry_id,paragraph_id,start_char,end_char,kind,quote FROM event WHERE method='explicit_surface_v1'"))
    actual_roles = set(db.execute("SELECT e.entry_id,e.paragraph_id,e.start_char,e.end_char,e.kind,p.start_char,p.end_char,p.surface,p.role FROM participant p JOIN event e ON e.id=p.event_id WHERE e.method='explicit_surface_v1'"))
    if (expected_entries,expected_events,expected_roles)!=(actual_entries,actual_events,actual_roles):
        raise ValueError('Raw EPUB / occurrence proposal mismatch')
    return dict(candidate_queue=len(expected_entries),event=len(expected_events),participant=len(expected_roles))


if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--chronology',required=True)
    p.add_argument('--db',required=True)
    a=p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro',uri=True) as db:
        print(json.dumps(verify(a.chronology,db),indent=2))
