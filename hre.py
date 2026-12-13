"""HRE 0.1: deterministic metadata-only EPUB compiler and fail-closed T0 kernel."""
import argparse
import hashlib
import json
import posixpath
import re
import unicodedata
import xml.etree.ElementTree as ET
from historical_kernel.temporal import interval, t0, validate_ledger, query
from pathlib import Path
from urllib.parse import unquote, urlsplit
from zipfile import ZipFile


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return (json.dumps(obj, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode()


def tag(e):
    return e.tag.rsplit('}', 1)[-1]


def nodes(root, name):
    return [e for e in root.iter() if tag(e) == name]


def text(e):
    return ''.join(e.itertext())


def normalized(s):
    return re.sub(r'\s+', '', unicodedata.normalize('NFKC', s))


def target(base, href):
    u = urlsplit(href)
    if u.scheme or u.netloc or u.query:
        raise ValueError('non-local EPUB link: ' + href)
    p = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(u.path))) if u.path else base
    if p.startswith(('/', '../')) or p == '..':
        raise ValueError('invalid EPUB path')
    return p, unquote(u.fragment)


def walk(e, path=''):
    yield path, e
    counts = {}
    for child in e:
        name = tag(child)
        counts[name] = counts.get(name, 0) + 1
        yield from walk(child, f'{path}/{name}[{counts[name]}]')


def compile_epub(path, kind):
    digest = sha(Path(path).read_bytes())
    sid = 'sha256:' + digest
    with ZipFile(path) as z:
        if len(z.namelist()) != len(set(z.namelist())):
            raise ValueError('duplicate ZIP member')
        def xml(member):
            return ET.fromstring(z.read(member))
        opf = nodes(xml('META-INF/container.xml'), 'rootfile')[0].attrib['full-path']
        package = xml(opf)
        manifest = {e.attrib['id']: target(opf, e.attrib['href'])[0] for e in nodes(package, 'item')}
        spine_el = nodes(package, 'spine')[0]
        spine = [manifest[e.attrib['idref']] for e in nodes(spine_el, 'itemref')]
        ncx = manifest[spine_el.attrib['toc']]
        roots = {p: xml(p) for p in dict.fromkeys(spine)}
        catalog = []
        def nav(e, volume=None):
            for n in e:
                if tag(n) != 'navPoint':
                    continue
                title = text(nodes(n, 'navLabel')[0]).strip()
                match = re.fullmatch(r'第([一二三四五])卷', title)
                current = '一二三四五'.index(match[1])+1 if match else volume
                member, fragment = target(ncx, nodes(n, 'content')[0].attrib['src'])
                root = roots.get(member)
                if root is None and member in z.namelist():
                    root = xml(member)
                hits = [] if root is None else [p for p, el in walk(root, '/'+tag(root)+'[1]') if not fragment or el.get('name') == fragment or el.get('id') == fragment or el.get('{http://www.w3.org/XML/1998/namespace}id') == fragment]
                located = root is not None and (not fragment or len(hits) == 1)
                numbered = re.match(r'^(\d+)\s*[、.．]\s*(.*)$', title)
                catalog.append(dict(id=n.attrib['id'], title=title, volume=current, number=int(numbered[1]) if numbered else None, work_title=numbered[2] if numbered else None, member=member, fragment=fragment, located=located, in_spine=member in spine, file_exists=root is not None, dom_path=hits[0] if located else None))
                nav(n, current)
        nav(nodes(xml(ncx), 'navMap')[0])
        blocks, markers, members = [], [], []
        for member, root in roots.items():
            member_hash = sha(z.read(member))
            members.append(dict(member=member, sha256=member_hash))
            p_index = -1
            for dom, e in walk(root, '/'+tag(root)+'[1]'):
                name = tag(e)
                if name == 'p':
                    p_index += 1
                if name not in ('p','h1','h2','h3','h4','h5','h6','li','td'):
                    continue
                raw = text(e)
                if not raw.strip():
                    continue
                locator = dict(source_id=sid, member=member, member_sha256=member_hash, dom_path=dom, text_sha256=sha(raw.encode()), kind=name, paragraph_index=p_index if name=='p' else None)
                locator['id'] = 'loc:' + sha(canonical([sid,member,dom]))
                blocks.append(locator)
                if kind == 'chronology' and name == 'p':
                    bold = [x for x in e.iter() if tag(x)=='span' and 'kindle-cn-bold' in x.get('class','').split()]
                    if bold:
                        markers.append(dict(locator_id=locator['id'], raw=text(bold[0]).strip(), status='candidate_unreviewed'))
        return dict(protocol='hre/0.1', source_id=sid, kind=kind, opf=opf, ncx=ncx, spine=spine, members=members, catalog=catalog, locators=blocks, date_markers=markers)


def verify(path, locator):
    if 'sha256:'+sha(Path(path).read_bytes()) != locator['source_id']:
        return False
    with ZipFile(path) as z:
        raw=z.read(locator['member'])
        if sha(raw)!=locator['member_sha256']:
            return False
        root=ET.fromstring(raw)
        matches=[e for p,e in walk(root,'/'+tag(root)+'[1]') if p==locator['dom_path']]
        return len(matches)==1 and sha(text(matches[0]).encode())==locator['text_sha256'] and locator['id']=='loc:'+sha(canonical([locator['source_id'],locator['member'],locator['dom_path']]))


def migrate(works, decisions, corpus):
    matches=[]
    for w in works:
        hits=[c for c in corpus['catalog'] if c['volume']==w['volume'] and c['work_title'] and normalized(c['work_title'])==normalized(w['title']) and c['located']]
        matches.append(dict(id=w['id'], title=w['title'], volume=w['volume'], target=hits[0]['id'] if len(hits)==1 else None, status='matched' if len(hits)==1 else 'unresolved'))
    if len({w['id'] for w in matches})!=len(matches):
        raise ValueError('duplicate work ID')
    if len({d['id'] for d in decisions})!=len(decisions):
        raise ValueError('duplicate decision ID')
    return dict(works=matches, decisions=[dict(id=d['id'],slug=d['slug'],path=d['path'],status='legacy_draft_unverified') for d in decisions])


def main():
    p=argparse.ArgumentParser(); p.add_argument('selected');p.add_argument('chronology');p.add_argument('--out',default='generated');a=p.parse_args()
    out=Path(a.out);out.mkdir(parents=True,exist_ok=True)
    for file,kind in [(a.selected,'selected'),(a.chronology,'chronology')]:
        c=compile_epub(file,kind); (out/(kind+'.json')).write_bytes(canonical(c))


if __name__=='__main__': main()
