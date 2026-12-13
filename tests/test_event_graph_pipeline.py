"""Exercise the actual upstream modules in repository CI."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from event_graph import build

try:
    from foundation import build as foundation_build
    from evidence import build as evidence_build
    from test_foundation import fixture
except ModuleNotFoundError as exc:
    if exc.name not in ('foundation','evidence','test_foundation'):
        raise
    foundation_build = None


@unittest.skipIf(foundation_build is None,'Upstream checkout unavailable')
class PipelineTests(unittest.TestCase):
    def test_full_pipeline(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            c,w=root/'c.epub',root/'w.epub'
            fixture(c,True)
            fixture(w,False)
            base,ev,out=root/'corpus.sqlite',root/'evidence.sqlite',root/'events.sqlite'
            foundation_build(c,w,base)
            evidence_build(base,ev)
            report=build(ev,out)
            self.assertEqual(report['candidate_queue'],3)
            self.assertEqual(report['event'],0)
            with sqlite3.connect(out) as db:
                self.assertEqual(db.execute('SELECT count(*) FROM temporal').fetchone()[0],3)
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
