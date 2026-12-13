"""Independent lxml audit against a local Foundation SQLite database."""
import argparse
import hashlib
import json
import posixpath
import sqlite3
from pathlib import Path
from urllib.parse import unquote
from zipfile import ZipFile
from lxml import etree


def verify(epub, db, kind):
    sid = hashlib.sha256(Path(epub).read_bytes()).hexdigest()
    with ZipFile(epub) as z:
        op = etree.fromstring(z.read('META-INF/container.xml')).xpath('//*[local-name()="rootfile"]')[0].get('full-path')
        package = etree.fromstring(z.read(op))
        manifest = {i.get('id'): i.get('href') for i in package.xpath('//*[local-name()="manifest"]/*')}
        paths = [posixpath.normpath(posixpath.join(posixpath.dirname(op), unquote(manifest[i.get('idref')]))) for i in package.xpath('//*[local-name()="spine"]/*')]
        actual = db.execute('SELECT path,sha256 FROM file WHERE source_id=? ORDER BY ordinal', (sid,)).fetchall()
        assert actual == [(p, hashlib.sha256(z.read(p)).hexdigest()) for p in paths], 'Spine or hash mismatch'
        expected = []
        candidates = []
        for path in paths:
            root = etree.fromstring(z.read(path))
            for i, p in enumerate(root.xpath('//*[local-name()="p"]')):
                pid = f'{sid}:{path}:p{i}'
                expected.append((pid, ''.join(p.itertext())))
                if kind == 'chronology' and p.get('class') == 'calibre5' and p.xpath('.//*[local-name()="span" and @class="kindle-cn-bold"]'):
                    candidates.append(pid)
        assert db.execute('SELECT id,text FROM paragraph WHERE source_id=? ORDER BY rowid', (sid,)).fetchall() == expected, 'Paragraph locator or text mismatch'
        actual_candidates = [r[0] for r in db.execute('SELECT e.id FROM entry e JOIN paragraph p ON e.id=p.id WHERE p.source_id=? ORDER BY e.rowid', (sid,))]
        assert actual_candidates == candidates, 'Candidate mismatch'
        return dict(spine=len(paths), paragraphs=len(expected), candidates=len(candidates))


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--chronology', required=True)
    p.add_argument('--works', required=True)
    p.add_argument('--db', required=True)
    a = p.parse_args()
    with sqlite3.connect(Path(a.db).resolve().as_uri()+'?mode=ro', uri=True) as db:
        print(json.dumps({k: verify(e, db, k) for k,e in [('chronology', a.chronology), ('works', a.works)]}, indent=2))
