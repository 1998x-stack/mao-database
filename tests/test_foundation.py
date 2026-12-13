import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from foundation import build, marker, normalize, target
from xml.etree import ElementTree as ET


def fixture(path, chronology):
    files = ['a.html', 'b.html', 'c.html']
    container = '<container><rootfiles><rootfile full-path="book/content.opf"/></rootfiles></container>'
    opf = '<package><manifest>' + ''.join(f'<item id="p{i}" href="{f}"/>' for i, f in enumerate(files)) + '<item id="toc" href="toc.ncx"/></manifest><spine toc="toc">' + ''.join(f'<itemref idref="p{i}"/>' for i in range(3)) + '</spine></package>'
    ncx = '<ncx><navMap><navPoint><navLabel><text>卷</text></navLabel><content src="a.html"/><navPoint><navLabel><text>01、测试</text></navLabel><content src="a.html"/></navPoint></navPoint></navMap></ncx>'
    a = '<html><body><h1>1935年</h1><p class="calibre5"><span class="kindle-cn-bold">1月2日</span>　虚构测试段落<a href="c.html#fn1">[1]</a></p></body></html>'
    b = '<html><body><p class="calibre5"><span class="kindle-cn-bold">同日</span>　虚构第二段</p><p class="calibre5">7<span class="kindle-cn-bold">月底或</span>8<span class="kindle-cn-bold">月初</span>　虚构第三段</p></body></html>'
    c = '<html><body><p class="fnote"><a id="fn1"/>虚构脚注</p></body></html>'
    if not chronology:
        a = '<html><body><p>虚构著作全文</p></body></html>'
        b = c = '<html><body><p>虚构内容</p></body></html>'
    with ZipFile(path, 'w') as z:
        for name, text in [('META-INF/container.xml', container), ('book/content.opf', opf), ('book/toc.ncx', ncx), ('book/a.html', a), ('book/b.html', b), ('book/c.html', c)]:
            z.writestr(name, text)


class FoundationTests(unittest.TestCase):
    def test_split_date(self):
        p = ET.fromstring('<p class="calibre5">7<span class="kindle-cn-bold">月底或</span>8<span class="kindle-cn-bold">月初</span>　测试</p>')
        self.assertEqual(marker(p), '7月底或8月初')

    def test_dates_do_not_invent_precision(self):
        self.assertEqual(normalize('2月30日', 1935, None)[0], None)
        self.assertEqual(normalize('同日', 1935, ('id', None)), (None, 'id', 'unresolved_relative'))
        self.assertEqual(normalize('3月上旬', 1935, None)[0], None)

    def test_local_targets(self):
        self.assertEqual(target('book/content.opf', 'a%20b.html#id'), ('book/a b.html', 'id'))
        for href in ['../../x', 'https://example.com/x', '/x']:
            with self.assertRaises(ValueError):
                target('book/content.opf', href)

    def test_import_and_reproducibility(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            c, w = root/'chron.epub', root/'works.epub'
            fixture(c, True)
            fixture(w, False)
            first, second = root/'one.sqlite', root/'two.sqlite'
            report = build(c, w, first)
            self.assertEqual(report, build(c, w, second))
            self.assertEqual(first.read_bytes(), second.read_bytes())
            self.assertEqual(report['chronology']['candidates'], 3)
            self.assertEqual(report['works']['numbered_works'], 1)
            with sqlite3.connect(first) as db:
                self.assertEqual(db.execute('SELECT raw_date,exact_date FROM entry ORDER BY rowid').fetchall(), [('1月2日', '1935-01-02'), ('同日', '1935-01-02'), ('7月底或8月初', None)])
                self.assertEqual(db.execute('SELECT COUNT(*) FROM link').fetchone()[0], 2)
                self.assertEqual(db.execute('SELECT COUNT(*) FROM search WHERE search MATCH ?', ('虚构测试',)).fetchone()[0], 1)
                self.assertEqual(db.execute('PRAGMA foreign_key_check').fetchall(), [])
            with self.assertRaises(FileExistsError):
                build(c, w, first)


if __name__ == '__main__':
    unittest.main()
