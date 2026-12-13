"""Local, version-addressed EPUB corpus. No network or model calls."""
import argparse
import hashlib
import json
import posixpath
import re
import sqlite3
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlsplit
from xml.etree import ElementTree as ET
from zipfile import ZipFile

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE source(id TEXT PRIMARY KEY, kind TEXT NOT NULL, archive_members INTEGER NOT NULL);
CREATE TABLE file(source_id TEXT REFERENCES source(id), path TEXT, ordinal INTEGER, sha256 TEXT NOT NULL, PRIMARY KEY(source_id,path), UNIQUE(source_id,ordinal));
CREATE TABLE nav(source_id TEXT REFERENCES source(id), ordinal INTEGER, title TEXT, target TEXT, fragment TEXT, volume INTEGER, PRIMARY KEY(source_id,ordinal));
CREATE TABLE paragraph(id TEXT PRIMARY KEY, source_id TEXT, path TEXT, ordinal INTEGER, class TEXT, text TEXT, xml TEXT, UNIQUE(source_id,path,ordinal), FOREIGN KEY(source_id,path) REFERENCES file(source_id,path));
CREATE TABLE link(paragraph_id TEXT REFERENCES paragraph(id), ordinal INTEGER, anchor TEXT, href TEXT, PRIMARY KEY(paragraph_id,ordinal));
CREATE TABLE entry(id TEXT PRIMARY KEY REFERENCES paragraph(id), year INTEGER, volume INTEGER, raw_date TEXT NOT NULL, exact_date TEXT, relative_to TEXT REFERENCES entry(id), status TEXT NOT NULL);
CREATE TABLE entry_paragraph(entry_id TEXT REFERENCES entry(id), paragraph_id TEXT UNIQUE REFERENCES paragraph(id), PRIMARY KEY(entry_id,paragraph_id));
CREATE VIRTUAL TABLE search USING fts5(paragraph_id UNINDEXED, text, tokenize='trigram');
'''


def digest(data):
    return hashlib.sha256(data).hexdigest()


def elements(root, name):
    return root.findall('.//{*}' + name)


def txt(node):
    return ''.join(node.itertext())


def target(base, href):
    u = urlsplit(href)
    if u.scheme or u.netloc or u.path.startswith('/'):
        raise ValueError('Nonlocal EPUB target: ' + href)
    path = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(u.path))) if u.path else base
    if path == '..' or path.startswith('../'):
        raise ValueError('EPUB target escapes archive')
    return path, unquote(u.fragment)


def marker(p):
    if p.get('class') != 'calibre5':
        return None
    bold = [s for s in elements(p, 'span') if s.get('class') == 'kindle-cn-bold']
    if not bold:
        return None
    prefix = txt(p).split('\u3000', 1)[0]
    if re.fullmatch(r'\d{1,2}月底或\d{1,2}月初', prefix):
        return prefix
    return txt(bold[0]).strip()


def normalize(raw, year, previous):
    if raw == '同日':
        return (previous[1], previous[0], 'inherited' if previous[1] else 'unresolved_relative') if previous else (None, None, 'unresolved_relative')
    m = re.fullmatch(r'(\d{1,2})月(\d{1,2})日', raw)
    if m and year:
        try:
            return date(year, int(m[1]), int(m[2])).isoformat(), None, 'exact'
        except ValueError:
            pass
    return None, None, 'unresolved'


def ingest(db, epub, kind):
    sid = digest(epub.read_bytes())
    with ZipFile(epub) as z:
        names = z.namelist()
        if len(names) != len(set(names)):
            raise ValueError('Duplicate archive member')
        op = elements(ET.fromstring(z.read('META-INF/container.xml')), 'rootfile')[0].get('full-path')
        package = ET.fromstring(z.read(op))
        manifest = {i.get('id'): i for i in elements(package, 'item')}
        spine = elements(package, 'spine')[0]
        paths = [target(op, manifest[i.get('idref')].get('href'))[0] for i in elements(spine, 'itemref')]
        if len(paths) != len(set(paths)):
            raise ValueError('Duplicate spine target')
        ncx_path = target(op, manifest[spine.get('toc')].get('href'))[0]
        ncx = ET.fromstring(z.read(ncx_path))
        db.execute('INSERT INTO source VALUES (?,?,?)', (sid, kind, len(names)))
        nav_count = works = 0
        volumes = {}
        for volume, top in enumerate(elements(ncx, 'navMap')[0].findall('{*}navPoint'), 1):
            for node in [top] + elements(top, 'navPoint'):
                title = txt(elements(node.find('{*}navLabel'), 'text')[0])
                path, fragment = target(ncx_path, node.find('{*}content').get('src'))
                if path not in names:
                    raise ValueError('Missing navigation target: ' + path)
                volumes[path] = volume
                db.execute('INSERT INTO nav VALUES (?,?,?,?,?,?)', (sid, nav_count, title, path, fragment, volume))
                nav_count += 1
                works += bool(re.match(r'^\d+、', title))
        year = volume = None
        previous = current = None
        counts = dict(spine=len(paths), nav=nav_count, numbered_works=works, paragraphs=0, candidates=0, same_day=0, exact=0, inherited=0, unresolved=0, unresolved_relative=0)
        for ordinal, path in enumerate(paths):
            data = z.read(path)
            root = ET.fromstring(data)
            db.execute('INSERT INTO file VALUES (?,?,?,?)', (sid, path, ordinal, digest(data)))
            group = re.sub(r'_split_\d+(?=\.html$)', '', path)
            new_volume = volumes.get(path, volume)
            if new_volume != volume:
                volume = new_volume
                year = previous = current = None
            if kind == 'chronology':
                h = elements(root, 'h1')
                if h:
                    m = re.match(r'^(\d{4})年', txt(h[0]).strip())
                    next_year = int(m[1]) if m else None
                    if next_year != year:
                        previous = None
                    year, current = next_year, None
                if ordinal and group != last_group:
                    current = None
            last_group = group
            for index, p in enumerate(elements(root, 'p')):
                pid = f'{sid}:{path}:p{index}'
                text = txt(p)
                db.execute('INSERT INTO paragraph VALUES (?,?,?,?,?,?,?)', (pid, sid, path, index, p.get('class'), text, ET.tostring(p, encoding='unicode')))
                db.execute('INSERT INTO search VALUES (?,?)', (pid, text))
                counts['paragraphs'] += 1
                for j, a in enumerate(elements(p, 'a')):
                    db.execute('INSERT INTO link VALUES (?,?,?,?)', (pid, j, a.get('id') or a.get('name'), a.get('href')))
                raw = marker(p) if kind == 'chronology' else None
                if raw is not None:
                    exact, relative, status = normalize(raw, year, previous)
                    db.execute('INSERT INTO entry VALUES (?,?,?,?,?,?,?)', (pid, year, volume, raw, exact, relative, status))
                    counts['candidates'] += 1
                    counts['same_day'] += raw == '同日'
                    counts[status] += 1
                    current, previous = pid, (pid, exact)
                if current and p.get('class') == 'calibre5':
                    db.execute('INSERT INTO entry_paragraph VALUES (?,?)', (current, pid))
        return dict(sha256=sid, archive_members=len(names), **counts)


def build(chronology, works, output):
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        staged = Path(temp) / 'corpus.sqlite'
        with sqlite3.connect(staged) as db:
            db.executescript(SCHEMA)
            report = {kind: ingest(db, Path(path), kind) for kind, path in [('chronology', chronology), ('works', works)]}
            if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                raise ValueError('Database integrity check failed')
        db.close()
        staged.replace(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chronology', required=True)
    parser.add_argument('--works', required=True)
    parser.add_argument('--output', default='.local/corpus.sqlite')
    args = parser.parse_args()
    print(json.dumps(build(args.chronology, args.works, args.output), indent=2, ensure_ascii=False))
