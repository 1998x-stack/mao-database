"""Local occurrence graph; proposals are not verified historical facts."""
import argparse
import hashlib
import json
import re
import sqlite3
import tempfile
from pathlib import Path

SCHEMA = '''
CREATE TABLE event(
 id TEXT PRIMARY KEY, entry_id TEXT NOT NULL, paragraph_id TEXT NOT NULL,
 start_char INTEGER NOT NULL, end_char INTEGER NOT NULL, quote TEXT NOT NULL,
 kind TEXT NOT NULL CHECK(length(trim(kind))>0), method TEXT NOT NULL,
 FOREIGN KEY(entry_id,paragraph_id) REFERENCES entry_paragraph(entry_id,paragraph_id));
CREATE TABLE participant(
 id TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES event(id),
 start_char INTEGER NOT NULL, end_char INTEGER NOT NULL, surface TEXT NOT NULL,
 role TEXT NOT NULL CHECK(length(trim(role))>0));
CREATE TABLE entity(
 id TEXT PRIMARY KEY, kind TEXT NOT NULL CHECK(kind IN ('person','organization','location','document','other')),
 label TEXT NOT NULL CHECK(length(trim(label))>0));
CREATE TABLE entity_alias(
 entity_id TEXT NOT NULL REFERENCES entity(id), name TEXT NOT NULL,
 PRIMARY KEY(entity_id,name));
CREATE TABLE identity_decision(
 participant_id TEXT NOT NULL REFERENCES participant(id), entity_id TEXT NOT NULL REFERENCES entity(id),
 status TEXT NOT NULL CHECK(status IN ('candidate','confirmed','rejected')),
 rationale TEXT NOT NULL CHECK(length(trim(rationale))>0),
 evidence_paragraph_id TEXT NOT NULL REFERENCES paragraph(id),
 PRIMARY KEY(participant_id,entity_id));
CREATE UNIQUE INDEX one_confirmed_identity ON identity_decision(participant_id) WHERE status='confirmed';
CREATE TABLE event_claim(event_id TEXT NOT NULL REFERENCES event(id), claim_id TEXT NOT NULL REFERENCES claim(id),
 PRIMARY KEY(event_id,claim_id));
CREATE VIEW event_context AS SELECT e.id,e.entry_id,e.kind,e.method,t.kind AS context_kind,t.value_json AS context_time
 FROM event e JOIN temporal t ON t.entry_id=e.entry_id;
CREATE VIEW candidate_queue AS SELECT e.id AS entry_id,t.kind AS context_kind,t.value_json AS context_time,
 (SELECT count(*) FROM event v WHERE v.entry_id=e.id) AS proposal_count
 FROM entry e JOIN temporal t ON t.entry_id=e.id;
CREATE TABLE legacy_node(id TEXT PRIMARY KEY, payload TEXT NOT NULL);
CREATE TABLE legacy_edge(ordinal INTEGER PRIMARY KEY, source TEXT NOT NULL REFERENCES legacy_node(id),
 target TEXT NOT NULL REFERENCES legacy_node(id), payload TEXT NOT NULL);
CREATE TRIGGER event_span BEFORE INSERT ON event
 WHEN NOT EXISTS(SELECT 1 FROM paragraph p JOIN entry_paragraph ep ON ep.paragraph_id=p.id
 WHERE p.id=NEW.paragraph_id AND ep.entry_id=NEW.entry_id AND NEW.start_char>=0 AND NEW.end_char>NEW.start_char
 AND NEW.end_char<=length(p.text) AND substr(p.text,NEW.start_char+1,NEW.end_char-NEW.start_char)=NEW.quote)
 BEGIN SELECT RAISE(ABORT,'Invalid event evidence span'); END;
CREATE TRIGGER participant_span BEFORE INSERT ON participant
 WHEN NOT EXISTS(SELECT 1 FROM event e JOIN paragraph p ON p.id=e.paragraph_id WHERE e.id=NEW.event_id
 AND NEW.start_char>=e.start_char AND NEW.end_char<=e.end_char AND NEW.end_char>NEW.start_char
 AND substr(p.text,NEW.start_char+1,NEW.end_char-NEW.start_char)=NEW.surface)
 BEGIN SELECT RAISE(ABORT,'Invalid participant evidence span'); END;
CREATE TRIGGER immutable_event BEFORE UPDATE ON event BEGIN SELECT RAISE(ABORT,'Event anchor is immutable'); END;
CREATE TRIGGER immutable_participant BEFORE UPDATE ON participant BEGIN SELECT RAISE(ABORT,'Participant anchor is immutable'); END;
CREATE INDEX event_entry_idx ON event(entry_id);
CREATE INDEX participant_event_idx ON participant(event_id);
CREATE INDEX alias_name_idx ON entity_alias(name);
'''
# Narrow, transparent pilot; names are surfaces, not canonical identities.
NAMES = '周恩来|刘少奇|朱德|邓小平|陈云|彭德怀|林彪|华国锋|李雪峰|赫鲁晓夫|胡乔木'
PILOT = re.compile(r'(毛泽东)(?:(?:同|与)(' + NAMES + r')谈话|(?:会见|接见)(' + NAMES + r'))')


def stable_id(prefix, *parts):
    return prefix + ':' + hashlib.sha256(json.dumps(parts, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def add_event(db, entry_id, paragraph_id, start, end, quote, kind, method='manual_proposal'):
    eid = stable_id('event', entry_id, paragraph_id, start, end, kind)
    db.execute('INSERT INTO event VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING',
               (eid, entry_id, paragraph_id, start, end, quote, kind, method))
    return eid


def add_participant(db, event_id, start, end, surface, role):
    pid = stable_id('participant', event_id, start, end, role)
    db.execute('INSERT INTO participant VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING',
               (pid, event_id, start, end, surface, role))
    return pid


def candidates(db, name):
    """Exact surface lookup only; even a single match needs review."""
    return db.execute('SELECT DISTINCT e.id,e.kind,e.label FROM entity e LEFT JOIN entity_alias a ON e.id=a.entity_id WHERE e.label=? OR a.name=? ORDER BY e.id', (name,name)).fetchall()


def record_identity(db, participant_id, entity_id, status, rationale, evidence_paragraph_id):
    db.execute('INSERT INTO identity_decision VALUES (?,?,?,?,?) ON CONFLICT(participant_id,entity_id) DO UPDATE SET status=excluded.status,rationale=excluded.rationale,evidence_paragraph_id=excluded.evidence_paragraph_id',
               (participant_id,entity_id,status,rationale,evidence_paragraph_id))


def propose(db):
    for entry_id, pid, text in db.execute('SELECT ep.entry_id,p.id,p.text FROM entry_paragraph ep JOIN paragraph p ON p.id=ep.paragraph_id ORDER BY p.rowid'):
        for m in PILOT.finditer(text):
            group = 2 if m[2] else 3
            eid = add_event(db,entry_id,pid,m.start(),m.end(),m[0],'conversation' if group==2 else 'meeting','explicit_surface_v1')
            for g,role in [(1,'grammatical_subject'),(group,'named_counterparty')]:
                add_participant(db,eid,m.start(g),m.end(g),m[g],role)


def import_legacy(db, nodes, edges):
    """Preserve original payloads separately; no inference of occurrences."""
    with Path(nodes).open(encoding='utf-8') as stream:
        for line in stream:
            if line.strip():
                node = json.loads(line)
                db.execute('INSERT INTO legacy_node VALUES (?,?)',(node['id'],line.rstrip('\n')))
    with Path(edges).open(encoding='utf-8') as stream:
        for ordinal,line in enumerate(stream):
            if line.strip():
                edge = json.loads(line)
                db.execute('INSERT INTO legacy_edge VALUES (?,?,?,?)',(ordinal,edge['source'],edge['target'],line.rstrip('\n')))


def enrich(db, nodes=None, edges=None):
    if bool(nodes) != bool(edges):
        raise ValueError('Both legacy paths are required together')
    if db.execute('SELECT count(*) FROM entry').fetchone() != db.execute('SELECT count(*) FROM temporal').fetchone():
        raise ValueError('Incomplete Evidence temporal table')
    db.executescript(SCHEMA)
    propose(db)
    if nodes:
        import_legacy(db,nodes,edges)
    return {table:db.execute('SELECT count(*) FROM '+table).fetchone()[0] for table in
            ('candidate_queue','event','participant','entity','identity_decision','event_claim','legacy_node','legacy_edge')}


def build(source, output, nodes=None, edges=None):
    output = Path(output)
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp)/'events.sqlite'
        src = sqlite3.connect(Path(source).resolve().as_uri()+'?mode=ro',uri=True)
        db = sqlite3.connect(staged)
        try:
            src.backup(db)
            db.execute('PRAGMA foreign_keys=ON')
            with db:
                report = enrich(db,nodes,edges)
                if db.execute('PRAGMA foreign_key_check').fetchall() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
                    raise ValueError('Database integrity check failed')
        finally:
            src.close()
            db.close()
        staged.replace(output)
    return report


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',default='.local/evidence.sqlite')
    p.add_argument('--output',default='.local/events.sqlite')
    p.add_argument('--legacy-nodes')
    p.add_argument('--legacy-edges')
    a = p.parse_args()
    print(json.dumps(build(a.source,a.output,a.legacy_nodes,a.legacy_edges),indent=2,sort_keys=True))
