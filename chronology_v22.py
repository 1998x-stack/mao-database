"""V2.2 chronology audit; no original passages are exported."""
import argparse
import calendar
import re
from datetime import date
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile
import xml.etree.ElementTree as ET
from hre import canonical, compile_epub, normalized, sha, tag, text, walk


def period(y,m,qual=''):
    last=calendar.monthrange(y,m)[1]
    spans={'':(1,last),'上旬':(1,10),'中旬':(11,20),'下旬':(21,last),'上中旬':(1,20),'中下旬':(11,last)}
    lo,hi=spans[qual]
    return [date(y,m,lo).isoformat(),date(y,m,hi).isoformat()]


def resolve(raw, year, previous=None):
    """Conservative calendar bounds; unbounded/fuzzy forms remain review items."""
    def result(kind,bounds=None,**extra):
        return dict(kind=kind,bounds=bounds,**extra)
    if year is None: return result('unknown_year')
    if raw in ('同日','同月','本月','同旬','同季'):
        if not previous or not previous.get('bounds'): return result('unresolved_relative')
        b=previous['bounds']; a,z=map(date.fromisoformat,b)
        if raw=='同日' and a==z and previous['kind'] in ('day','relative_day'): return result('relative_day',b)
        if raw in ('同月','本月') and (a.year,a.month)==(z.year,z.month): return result('relative_month',period(a.year,a.month))
        if raw=='同旬' and previous['kind'] in ('ten_day','relative_ten_day') and previous.get('qual') in ('上旬','中旬','下旬'):
            return result('relative_ten_day',b,qual=previous['qual'])
        return result('unresolved_relative')
    raw=re.sub(r'(?<=日)一(?=\d)', '—', raw)
    if raw=='本年': return result('year',[date(year,1,1).isoformat(),date(year,12,31).isoformat()])
    if raw in ('春','夏','秋','冬','春夏','夏秋','春夏间','夏秋间','夏初'): return result('season_unbounded')
    def endpoint(s,y,m=None):
        q=re.fullmatch(r'(?:(\d{4})年)?(?:(\d{1,2})月)?(?:(\d{1,2})日|(上中旬|中下旬|上旬|中旬|下旬))?',s)
        if not q or not (q[2] or (m and q[3])): raise ValueError('unsupported endpoint')
        yy=int(q[1]) if q[1] else y; mm=int(q[2]) if q[2] else m
        if q[3]:
            d=date(yy,mm,int(q[3])).isoformat();return [d,d],'day',None
        return period(yy,mm,q[4] or ''),'ten_day' if q[4] else 'month',q[4]
    try:
        m=re.fullmatch(r'(\d{4})年[—–-](\d{4})年',raw)
        if m:
            a,z=map(int,m.groups())
            if a>z:return result('invalid_date')
            return result('year_range',[date(a,1,1).isoformat(),date(z,12,31).isoformat()])
        if '—' in raw or '–' in raw or '-' in raw:
            a,z=re.split('[—–-]',raw); x,_,_=endpoint(a,year); d=date.fromisoformat(x[0]); b,_,_=endpoint(z,d.year,d.month)
            if x[0]>b[1]: return result('invalid_or_cross_year')
            return result('range',[x[0],b[1]])
        if '、' in raw:
            parts=raw.split('、'); dates=[]; y=year; m=None
            for p in parts:
                b,k,_=endpoint(p,y,m);d=date.fromisoformat(b[0]);y,m=d.year,d.month
                if k!='day':return result('unsupported_list')
                dates.append(b[0])
            return result('date_list',[min(dates),max(dates)],dates=dates)
        b,k,q=endpoint(raw,year)
        return result(k,b,**({'qual':q} if q else {}))
    except (ValueError,TypeError,IndexError):return result('unresolved_or_invalid')


def audit(epub):
    c=compile_epub(epub,'chronology'); loc={x['id']:x for x in c['locators']}; bymember=defaultdict(list)
    for m in c['date_markers']:bymember[loc[m['locator_id']]['member']].append(m)
    catalogs=defaultdict(list)
    for row in c['catalog']:catalogs[row['member']].append(row)
    remap=[]; records=[]; files=[]; prior=None; prior_id=None; previous_group=None; year=None; year_source=None
    with ZipFile(epub) as z:
        for member in c['spine']:
            root=ET.fromstring(z.read(member)); paths=list(walk(root,'/'+tag(root)+'[1]')); member_sha=sha(z.read(member))
            headings=[(p,e) for p,e in paths if tag(e) in ('h1','h2','h3')]; bodies=[(p,e) for p,e in paths if tag(e)=='body']
            for row in catalogs[member]:
                hits=[(p,e) for p,e in headings if normalized(text(e))==normalized(row['title'])]
                # Preserve original failure; never claim a body fallback is an exact anchor.
                if row['located']: status='original_anchor'; p,e=next((p,e) for p,e in paths if p==row['dom_path'])
                elif len(hits)==1: status='unique_heading'; p,e=hits[0]
                elif len(bodies)==1: status='file_body_fallback'; p,e=bodies[0]
                else: status='unresolved'; p,e=None,None
                remap.append(dict(catalog_id=row['id'],member=member,original_fragment=row['fragment'],original_located=row['located'],status=status,dom_path=p,member_sha256=member_sha,text_sha256=sha(text(e).encode()) if e is not None else None))
            g=re.sub(r'_split_\d+(?=\.html$)','',member)
            if g!=previous_group:
                prior=None;prior_id=None;year=None;year_source=None
                yh=[(p,e) for p,e in headings if re.match(r'^\s*\d{4}年',text(e))]
                if len(yh)==1:
                    p,e=yh[0]; heading=text(e).strip(); match=re.match(r'(\d{4})年(?:[—–-](\d{4})年)?',heading)
                    if not match[2] or match[1]==match[2]:year=int(match[1]);year_source=dict(member=member,dom_path=p)
            previous_group=g
            path_index=dict(paths)
            for m in bymember[member]:
                l=loc[m['locator_id']]; paragraph=path_index[l['dom_path']]; raw=m['raw']; marker=raw
                if not text(paragraph).lstrip().startswith(raw):
                    # The first bold span may be only part of a date; retain the original candidate.
                    candidate=re.split(r'\s+',text(paragraph).strip(),maxsplit=1)[0]
                    marker=candidate if re.fullmatch(r'[\d月日初底或]+',candidate) and len(candidate)<=20 else None
                parsed=resolve(marker,year,prior) if marker else dict(kind='nonleading_marker',bounds=None)
                relative=marker in ('同日','同月','本月','同旬','同季')
                record=dict(locator_id=l['id'],member=member,paragraph_index=l['paragraph_index'],raw=raw,interpreted_marker=marker,chapter_year=year,year_source=year_source,previous_marker_id=prior_id if relative else None,**parsed,status='parsed_draft' if parsed['bounds'] else 'needs_review')
                records.append(record);prior=parsed;prior_id=l['id']
            files.append(dict(member=member,group=g,chapter_year=year,candidate_count=len(bymember[member])))
    if len(records)!=len(c['date_markers']) or len({r['locator_id'] for r in records})!=len(records):raise ValueError('coverage mismatch')
    return dict(protocol='hre/0.2',source_id=c['source_id'],catalog=remap,files=files,dates=records,summary=dict(catalog=dict(Counter(x['status'] for x in remap)),date_status=dict(Counter(x['status'] for x in records)),date_kinds=dict(Counter(x['kind'] for x in records)),files=len(files),candidates=len(records)))


def main():
    p=argparse.ArgumentParser();p.add_argument('epub');p.add_argument('--out',required=True);a=p.parse_args();out=Path(a.out);out.parent.mkdir(parents=True,exist_ok=True);r=audit(a.epub);out.write_bytes(canonical(r));print(r['summary'])

if __name__=='__main__':main()
