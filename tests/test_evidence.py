import sqlite3
import tempfile
import unittest
from pathlib import Path

from evidence import add_evidence, build, parse_time
from foundation import build as foundation_build
from test_foundation import fixture


class EvidenceTests(unittest.TestCase):
    def test_calendar_and_relative(self):
        self.assertEqual(parse_time('2月29日',1936)['kind'],'day')
        for raw in ('2月29日','4月31日','0月1日','1月0日'):
            self.assertEqual(parse_time(raw,1935)['kind'],'unresolved')
        day = parse_time('4月14日',1935)
        self.assertEqual(parse_time('同日',1935,day),day)
        self.assertEqual(parse_time('同月',1935,day),dict(kind='month',year=1935,month=4))
        self.assertEqual(parse_time('同旬',1935,parse_time('3月上旬',1935))['period'],'上旬')

    def test_ambiguity_and_ranges(self):
        r = parse_time('12月15日一1965年1月14日',1964)
        self.assertEqual(r['parts'][1]['year'],1965)
        self.assertEqual(parse_time('同日',1964,r)['kind'],'unresolved_relative')
        self.assertEqual(parse_time('12月31日—1月2日',1964)['kind'],'unresolved')
        self.assertEqual(parse_time('7月7日或8日',1964)['kind'],'alternatives')
        self.assertEqual(parse_time('6月3日、8日、25日',1964)['parts'][2]['day'],25)
        self.assertEqual(parse_time('4月14日前后',1935)['kind'],'fuzzy')
        self.assertEqual(parse_time('本年冬',1935)['kind'],'season')
        self.assertEqual(parse_time('7月底或8月初',1964)['kind'],'alternatives')

    def test_build_and_evidence(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            c,w = root/'c.epub',root/'w.epub'
            fixture(c,True)
            fixture(w,False)
            source,out = root/'source.sqlite',root/'evidence.sqlite'
            foundation_build(c,w,source)
            original = source.read_bytes()
            report = build(source,out)
            self.assertEqual(source.read_bytes(),original)
            self.assertEqual(report['temporal'],{'alternatives':1,'day':2})
            self.assertEqual(report['link_resolution'],{'resolved':1})
            second = root/'second.sqlite'
            self.assertEqual(build(source,second),report)
            self.assertEqual(out.read_bytes(),second.read_bytes())
            with sqlite3.connect(out) as db:
                db.execute('PRAGMA foreign_keys=ON')
                pid,text = db.execute('SELECT p.id,p.text FROM paragraph p JOIN entry e ON e.id=p.id ORDER BY e.rowid LIMIT 1').fetchone()
                db.execute("INSERT INTO claim VALUES ('c','synthetic claim','unverified',NULL,NULL,NULL)")
                add_evidence(db,'c',pid,0,3,text[:3],'context')
                with self.assertRaises(ValueError):
                    add_evidence(db,'c',pid,0,3,'bad','supports')
                with self.assertRaises(sqlite3.IntegrityError):
                    db.execute('INSERT INTO claim_evidence VALUES (?,?,?,?,?,?)',('c',pid,0,3,'bad','supports'))
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(),[])
            with self.assertRaises(FileExistsError):
                build(source,out)


if __name__ == '__main__':
    unittest.main()
