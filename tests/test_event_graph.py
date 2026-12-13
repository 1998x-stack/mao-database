import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from event_graph import add_event, add_participant, build, candidates, enrich, record_identity


def fixture(db):
    # Minimal exact contract of Foundation + Evidence; synthetic source text.
    db.executescript('''
    PRAGMA foreign_keys=ON;
    CREATE TABLE paragraph(id TEXT PRIMARY KEY,text TEXT);
    CREATE TABLE entry(id TEXT PRIMARY KEY REFERENCES paragraph(id));
    CREATE TABLE entry_paragraph(entry_id TEXT REFERENCES entry(id),paragraph_id TEXT UNIQUE REFERENCES paragraph(id),PRIMARY KEY(entry_id,paragraph_id));
    CREATE TABLE temporal(entry_id TEXT PRIMARY KEY REFERENCES entry(id),kind TEXT,value_json TEXT);
    CREATE TABLE claim(id TEXT PRIMARY KEY);
    INSERT INTO paragraph VALUES ('p1','毛泽东同陈云谈话。毛泽东同陈云谈话。'),('p2','毛泽东会见陈云。'),('p3','没有事件。');
    INSERT INTO entry VALUES ('p1'),('p2'),('p3');
    INSERT INTO entry_paragraph VALUES ('p1','p1'),('p2','p2'),('p3','p3');
    INSERT INTO temporal VALUES ('p1','day','{}'),('p2','day','{}'),('p3','unresolved','{}');
    ''')


class EventGraphTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(':memory:')
        fixture(self.db)
        self.report = enrich(self.db)

    def tearDown(self):
        self.db.close()

    def test_occurrence_not_triple(self):
        self.assertEqual(self.report['candidate_queue'],3)
        self.assertEqual(self.report['event'],3)
        self.assertEqual(self.report['participant'],6)
        self.assertEqual(self.db.execute('SELECT count(DISTINCT id) FROM event').fetchone()[0],3)
        self.assertEqual(self.db.execute('SELECT proposal_count FROM candidate_queue WHERE entry_id=?',('p3',)).fetchone()[0],0)
        self.assertEqual(self.report['identity_decision'],0)
        self.assertEqual(self.db.execute('SELECT count(*) FROM event_context').fetchone()[0],3)

    def test_invalid_evidence_and_scope(self):
        with self.assertRaises(sqlite3.IntegrityError):
            add_event(self.db,'p1','p2',0,2,'毛泽','other')
        with self.assertRaises(sqlite3.IntegrityError):
            add_event(self.db,'p1','p1',0,2,'错误','other')
        eid = self.db.execute('SELECT id FROM event WHERE entry_id=? ORDER BY start_char',('p1',)).fetchone()[0]
        with self.assertRaises(sqlite3.IntegrityError):
            add_participant(self.db,eid,0,2,'错误','other')
        with self.assertRaises(sqlite3.IntegrityError):
            add_participant(self.db,eid,9,12,'毛泽东','other')
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute('UPDATE event SET quote=? WHERE id=?',('错误',eid))
        with self.assertRaises(sqlite3.IntegrityError):
            add_event(self.db,'p1','p1',0,8,'错误','conversation')

    def test_homonyms_and_explicit_identity(self):
        self.db.executemany('INSERT INTO entity VALUES (?,?,?)',[('a','person','陈云'),('b','person','陈云')])
        self.db.executemany('INSERT INTO entity_alias VALUES (?,?)',[('a','同名'),('b','同名')])
        self.assertEqual(len(candidates(self.db,'同名')),2)
        self.assertEqual(len(candidates(self.db,'陈云')),2)
        pid = self.db.execute('SELECT id FROM participant WHERE surface=? LIMIT 1',('陈云',)).fetchone()[0]
        record_identity(self.db,pid,'a','candidate','synthetic hypothesis','p1')
        record_identity(self.db,pid,'b','candidate','synthetic hypothesis','p2')
        record_identity(self.db,pid,'a','confirmed','synthetic review','p1')
        with self.assertRaises(sqlite3.IntegrityError):
            record_identity(self.db,pid,'b','confirmed','synthetic conflicting review','p2')
        record_identity(self.db,pid,'a','rejected','synthetic correction','p1')
        record_identity(self.db,pid,'b','confirmed','synthetic review','p2')
        self.assertEqual(self.db.execute("SELECT entity_id FROM identity_decision WHERE status='confirmed'").fetchone()[0],'b')

    def test_copy_reproducibility_legacy(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            source,one,two=root/'in.sqlite',root/'one.sqlite',root/'two.sqlite'
            with sqlite3.connect(source) as db:
                fixture(db)
            old=source.read_bytes()
            nodes,edges=root/'n.jsonl',root/'e.jsonl'
            nodes.write_text('{"id":"a"}\n{"id":"b"}\n',encoding='utf-8')
            edges.write_text('{"source":"a","target":"b"}\n'*2,encoding='utf-8')
            report=build(source,one,nodes,edges)
            self.assertEqual(report,build(source,two,nodes,edges))
            self.assertEqual(one.read_bytes(),two.read_bytes())
            self.assertEqual(source.read_bytes(),old)
            self.assertEqual((report['legacy_node'],report['legacy_edge'],report['event']),(2,2,3))
            with sqlite3.connect(one) as db:
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaises(FileExistsError):
                build(source,one)
            edges.write_text('{"source":"a","target":"absent"}\n',encoding='utf-8')
            bad=root/'bad.sqlite'
            with self.assertRaises(sqlite3.IntegrityError):
                build(source,bad,nodes,edges)
            self.assertFalse(bad.exists())

    def test_incomplete_temporal_rejected(self):
        with sqlite3.connect(':memory:') as db:
            fixture(db)
            db.execute("DELETE FROM temporal WHERE entry_id='p3'")
            with self.assertRaises(ValueError):
                enrich(db)


if __name__ == '__main__':
    unittest.main()
