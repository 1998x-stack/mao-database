"""Add auditable temporal and evidence views to a local Foundation database."""
import argparse
import json
import re
import sqlite3
import tempfile
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree as ET

from foundation import target

SCHEMA = '''
CREATE TABLE temporal(entry_id TEXT PRIMARY KEY REFERENCES entry(id), kind TEXT NOT NULL,
    value_json TEXT NOT NULL, relative_to TEXT REFERENCES entry(id));
CREATE TABLE link_resolution(paragraph_id TEXT, ordinal INTEGER, status TEXT NOT NULL,
    target_path TEXT, fragment TEXT, target_paragraph_id TEXT REFERENCES paragraph(id),
    PRIMARY KEY(paragraph_id,ordinal), FOREIGN KEY(paragraph_id,ordinal) REFERENCES link(paragraph_id,ordinal));
CREATE TABLE claim(id TEXT PRIMARY KEY, statement TEXT NOT NULL,
    epistemic_status TEXT NOT NULL CHECK(epistemic_status IN ('unverified','supported','disputed','rejected')),
    event_time TEXT, knowledge_time TEXT, record_time TEXT);
CREATE TABLE claim_evidence(claim_id TEXT REFERENCES claim(id), paragraph_id TEXT REFERENCES paragraph(id),
    start_char INTEGER NOT NULL, end_char INTEGER NOT NULL, quote TEXT NOT NULL,
    stance TEXT NOT NULL CHECK(stance IN ('supports','contradicts','context')),
    PRIMARY KEY(claim_id,paragraph_id,start_char,end_char,stance));
CREATE TRIGGER evidence_insert BEFORE INSERT ON claim_evidence
WHEN NOT EXISTS (SELECT 1 FROM paragraph WHERE id=NEW.paragraph_id AND
    NEW.start_char>=0 AND NEW.end_char>NEW.start_char AND NEW.end_char<=length(text)
    AND substr(text,NEW.start_char+1,NEW.end_char-NEW.start_char)=NEW.quote)
BEGIN SELECT RAISE(ABORT,'Evidence span mismatch'); END;
CREATE TRIGGER evidence_update BEFORE UPDATE ON claim_evidence
BEGIN SELECT RAISE(ABORT,'Evidence spans are immutable; replace explicitly'); END;
'''
PERIOD = r'上中旬|中下旬|上半月|下半月|上旬|中旬|下旬|初|底'
SEASON = r'春夏间|夏秋间|春夏|夏秋|夏初|春|夏|秋|冬'


def atom(raw, year, month=None):
    m = re.fullmatch(r'(?:(\d{4})年)?(?:(\d{1,2})月)?(?:(\d{1,2})日)?(早晨|上午|下午|晚|夜)?', raw)
    if m and any(m.group(i) for i in (1,2,3)):
        y = int(m[1]) if m[1] else year
        mo = int(m[2]) if m[2] else month if m[3] else None
        d = int(m[3]) if m[3] else None
        try:
            date(y, mo or 1, d or 1)
            if (d is not None and (not mo or d == 0)) or (m[2] and not mo):
                return None
        except (ValueError, TypeError):
            return None
        result = dict(kind='day' if d else 'month' if mo else 'year', year=y)
        if mo:
            result['month'] = mo
        if d:
            result['day'] = d
        if m[4]:
            result['daypart'] = m[4]
        return result
    m = re.fullmatch(r'(?:(\d{4})年)?(?:(\d{1,2})月)?(' + PERIOD + ')', raw)
    if m:
        y, mo = int(m[1]) if m[1] else year, int(m[2]) if m[2] else month
        if y and mo and 1 <= mo <= 12:
            return dict(kind='period', year=y, month=mo, period=m[3])
    m = re.fullmatch(r'(?:(\d{4})年|本年)?(' + SEASON + ')', raw)
    if m:
        return dict(kind='season', year=int(m[1]) if m[1] else year, season=m[2])
    if raw in ('本年','上半年','下半年','学期末','本学期末','暑假','开学后'):
        return dict(kind='year_marker', year=year, marker=raw)
    return None


def parse_time(raw, year, previous=None):
    """Symbolic periods and alternatives are not single exact dates."""
    if raw in ('同日','同月','本月','同旬','同季'):
        p = previous or {}
        if raw == '同日' and p.get('kind') == 'day':
            return {k:v for k,v in p.items() if k != 'daypart'}
        if raw in ('同月','本月') and p.get('month') and p.get('kind') in ('day','month','period'):
            return dict(kind='month', year=p['year'], month=p['month'])
        if raw == '同旬' and p.get('kind') == 'period':
            return dict(p)
        if raw == '同季' and p.get('kind') == 'season':
            return dict(p)
        return dict(kind='unresolved_relative', year=year)
    value = atom(raw, year)
    if value:
        return value
    m = re.fullmatch(r'(.+?)(前后|左右|以前|以后|前|后)', raw)
    if m:
        base = atom(m[1], year)
        if base:
            return dict(kind='fuzzy', base=base, modifier=m[2])
    s = raw.replace('（或','或').replace('）','').replace('一','—').replace('至','—')
    for sep, kind in [(r'—','range'),(r'或','alternatives'),(r'[、，和]','list')]:
        parts = re.split(sep,s)
        if len(parts) == 1 or (kind == 'range' and len(parts) != 2):
            continue
        values = []
        y, mo = year, None
        for part in parts:
            v = atom(part, y, mo)
            if not v:
                break
            if kind in ('range','alternatives') and values and v.get('month',0) and mo and v['month'] < mo and not re.match(r'\d{4}年',part):
                # Rollover is not assumed: ambiguous chronology remains unresolved.
                break
            values.append(v)
            y, mo = v['year'], v.get('month')
        if len(values) == len(parts):
            if kind == 'range':
                def key(v):
                    return (v['year'],v.get('month',0),v.get('day',0))
                if key(values[1]) < key(values[0]) and values[0].get('kind') != 'period':
                    continue
            return dict(kind=kind, parts=values)
    return dict(kind='unresolved', year=year)


def enrich(db):
    db.executescript(SCHEMA)
    previous = prev_id = scope = None
    for eid, raw, year, volume, sid in db.execute('SELECT e.id,e.raw_date,e.year,e.volume,p.source_id FROM entry e JOIN paragraph p ON p.id=e.id ORDER BY e.rowid'):
        new_scope = (sid,year,volume)
        if new_scope != scope:
            previous = prev_id = None
        value = parse_time(raw,year,previous)
        relative = prev_id if raw in ('同日','同月','本月','同旬','同季') else None
        db.execute('INSERT INTO temporal VALUES (?,?,?,?)',(eid,value['kind'],json.dumps(value,ensure_ascii=False,sort_keys=True),relative))
        previous,prev_id,scope = value,eid,new_scope
    files = set(db.execute('SELECT source_id,path FROM file'))
    anchors = {}
    for sid,path,pid,xml in db.execute('SELECT source_id,path,id,xml FROM paragraph'):
        for node in ET.fromstring(xml).iter():
            for anchor in set(filter(None,(node.get('id'),node.get('name')))):
                anchors.setdefault((sid,path,anchor),[]).append(pid)
    for pid,ordinal,sid,path,href in db.execute('SELECT p.id,l.ordinal,p.source_id,p.path,l.href FROM link l JOIN paragraph p ON p.id=l.paragraph_id WHERE l.href IS NOT NULL'):
        dest = frag = resolved = None
        if urlsplit(href).scheme or urlsplit(href).netloc:
            status = 'external'
        else:
            try:
                dest,frag = target(path,href)
            except ValueError:
                status = 'invalid_target'
            else:
                matches = anchors.get((sid,dest,frag),[])
                if (sid,dest) not in files:
                    status = 'outside_spine'
                elif not frag:
                    status = 'file_only'
                elif len(matches) == 1:
                    status,resolved = 'resolved',matches[0]
                else:
                    status = 'ambiguous' if matches else 'anchor_not_indexed'
        db.execute('INSERT INTO link_resolution VALUES (?,?,?,?,?,?)',(pid,ordinal,status,dest,frag,resolved))
    return {table:dict(db.execute(f'SELECT {field},COUNT(*) FROM {table} GROUP BY {field}')) for table,field in [('temporal','kind'),('link_resolution','status')]}


def add_evidence(db, claim_id, paragraph_id, start, end, quote, stance):
    row = db.execute('SELECT text FROM paragraph WHERE id=?',(paragraph_id,)).fetchone()
    if not row or not (0 <= start < end <= len(row[0])) or row[0][start:end] != quote:
        raise ValueError('Evidence span does not match the source paragraph')
    db.execute('INSERT INTO claim_evidence VALUES (?,?,?,?,?,?)',(claim_id,paragraph_id,start,end,quote,stance))


def build(source, output):
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp)/'evidence.sqlite'
        src = sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)
        db = sqlite3.connect(staged)
        try:
            src.backup(db)
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                report = enrich(db)
                if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Database integrity check failed')
        finally:
            src.close()
            db.close()
        staged.replace(output)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='.local/corpus.sqlite')
    parser.add_argument('--output',default='.local/evidence.sqlite')
    a = parser.parse_args()
    print(json.dumps(build(a.source,a.output),ensure_ascii=False,indent=2,sort_keys=True))
