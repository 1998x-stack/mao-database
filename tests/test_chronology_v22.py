import json
import os
import unittest
from pathlib import Path
from chronology_v22 import audit, resolve
from hre import canonical, compile_epub

# Fixed expected calendar semantics, not a sample of independently annotated historical events.
CASES = [
    ('2月29日', 1960, 'day', ['1960-02-29']*2),
    ('2月29日', 1959, 'unresolved_or_invalid', None),
    ('4月31日', 1959, 'unresolved_or_invalid', None),
    ('2月', 1960, 'month', ['1960-02-01','1960-02-29']),
    ('2月下旬', 1959, 'ten_day', ['1959-02-21','1959-02-28']),
    ('3月上中旬', 1959, 'ten_day', ['1959-03-01','1959-03-20']),
    ('5月26日—6月3日', 1938, 'range', ['1938-05-26','1938-06-03']),
    ('12月20日一1962年1月10日', 1961, 'range', ['1961-12-20','1962-01-10']),
    ('12月20日—1月10日', 1961, 'invalid_or_cross_year', None),
    ('4月1日、4日', 1927, 'date_list', ['1927-04-01','1927-04-04']),
    ('1934年—1935年', 1935, 'year_range', ['1934-01-01','1935-12-31']),
    ('本年', 1937, 'year', ['1937-01-01','1937-12-31']),
    ('春', 1937, 'season_unbounded', None),
    ('4月20日前后', 1930, 'unresolved_or_invalid', None),
    ('7月底或8月初', 1965, 'unresolved_or_invalid', None),
    ('同日', 1937, 'unresolved_relative', None),
    ('5月1日', None, 'unknown_year', None),
]

class DateSemanticsTests(unittest.TestCase):
    def test_calendar_examples(self):
        for raw,y,k,b in CASES:
            with self.subTest(raw=raw,y=y):
                r=resolve(raw,y);self.assertEqual((r['kind'],r['bounds']),(k,b))
    def test_relative_chain(self):
        a=resolve('5月26日',1938);b=resolve('同日',1938,a);c=resolve('同日',1938,b)
        self.assertEqual(c['bounds'],['1938-05-26']*2)
    def test_relative_range_not_day(self):
        for raw in ('5月26日—6月3日','4月1日、4日','5月','5月中旬'):
            with self.subTest(raw=raw):self.assertIsNone(resolve('同日',1938,resolve(raw,1938))['bounds'])
    def test_relative_month_and_ten_day(self):
        self.assertEqual(resolve('同月',1938,resolve('5月26日',1938))['bounds'],['1938-05-01','1938-05-31'])
        self.assertEqual(resolve('同旬',1938,resolve('5月中旬',1938))['bounds'],['1938-05-11','1938-05-20'])
    def test_invalid_previous_not_skipped(self):
        self.assertIsNone(resolve('同日',1938,resolve('不明',1938))['bounds'])

@unittest.skipUnless(os.getenv('HRE_CHRONOLOGY'),'private source not supplied')
class RealChronologyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.epub=os.environ['HRE_CHRONOLOGY'];cls.a=audit(cls.epub);cls.c=compile_epub(cls.epub,'chronology')
    def test_coverage(self):
        self.assertEqual(len(self.a['dates']),16136)
        self.assertEqual({r['locator_id'] for r in self.a['dates']},{r['locator_id'] for r in self.c['date_markers']})
        self.assertEqual([r['member'] for r in self.a['files']],self.c['spine'])
        self.assertTrue(all(r['status'] in ('parsed_draft','needs_review') for r in self.a['dates']))
    def test_anchor_recovery_not_original(self):
        self.assertEqual(len(self.a['catalog']),123)
        self.assertEqual(self.a['summary']['catalog'],{'unique_heading':95,'file_body_fallback':28})
        self.assertTrue(all(not r['original_located'] and r['dom_path'] for r in self.a['catalog']))
    def test_split_relative(self):
        records=self.a['dates']; first=next(i for i,r in enumerate(records) if r['member']=='text/part0039_split_001.html')
        self.assertEqual(records[first]['raw'],'同日');self.assertEqual(records[first]['previous_marker_id'],records[first-1]['locator_id']);self.assertEqual(records[first]['bounds'],records[first-1]['bounds'])
    def test_deterministic(self):self.assertEqual(canonical(self.a),canonical(audit(self.epub)))
    def test_broken_bold(self):
        r=next(r for r in self.a['dates'] if r['raw']=='月底或');self.assertEqual(r['interpreted_marker'],'7月底或8月初');self.assertEqual(r['status'],'needs_review')
    def test_no_cross_group_relative_reference(self):
        groups={f['member']:f['group'] for f in self.a['files']}; index={r['locator_id']:r for r in self.a['dates']}
        for r in self.a['dates']:
            if r['previous_marker_id']:self.assertEqual(groups[r['member']],groups[index[r['previous_marker_id']]['member']])

class SyntheticSpineTests(unittest.TestCase):
    def test_split_and_reset(self):
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile
        with TemporaryDirectory() as td:
            path=Path(td)/'fixture.epub'
            with ZipFile(path,'w') as z:
                z.writestr('META-INF/container.xml','<container><rootfile full-path="book.opf"/></container>')
                z.writestr('book.opf','<package><manifest><item id="toc" href="toc.ncx"/><item id="a" href="a_split_000.html"/><item id="b" href="a_split_001.html"/><item id="c" href="b.html"/></manifest><spine toc="toc"><itemref idref="a"/><itemref idref="b"/><itemref idref="c"/></spine></package>')
                z.writestr('toc.ncx','<ncx><navMap><navPoint id="n1"><navLabel><text>1938年</text></navLabel><content src="a_split_000.html#missing"/></navPoint><navPoint id="n2"><navLabel><text>另一章节</text></navLabel><content src="b.html#missing"/></navPoint></navMap></ncx>')
                def html(heading,marker):return '<html><body>'+heading+'<div class="chapter"><p class="calibre5"><span class="kindle-cn-bold">'+marker+'</span>示例</p></div></body></html>'
                z.writestr('a_split_000.html',html('<h1>1938年</h1>','5月26日'))
                z.writestr('a_split_001.html',html('','同日'))
                z.writestr('b.html',html('<h1>1938年</h1>','同日'))
            r=audit(path);self.assertEqual(r['summary']['candidates'],3)
            self.assertEqual([x['status'] for x in r['catalog']],['unique_heading','file_body_fallback'])
            self.assertEqual([x['bounds'] for x in r['dates']],[['1938-05-26']*2,['1938-05-26']*2,None])
            self.assertEqual(r['dates'][1]['previous_marker_id'],r['dates'][0]['locator_id'])
            self.assertIsNone(r['dates'][2]['previous_marker_id'])
