"""Fail-closed date and evidence constraints for HRE 0.1."""
import re
from datetime import date


def interval(value):
    """Strict ISO date interval; unknown is None, partial precision not rounded to a day."""
    if value is None:
        return None
    if not isinstance(value,list) or len(value)!=2:
        raise ValueError('expected [earliest, latest]')
    if any(not isinstance(v,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',v) for v in value):
        raise ValueError('expected full ISO dates')
    a,b=map(date.fromisoformat,value)
    if a>b:
        raise ValueError('reversed interval')
    return a,b


def t0(evidence, availability, actor, cutoff):
    """Strict earlier-than day boundary. Retrospective evidence is never admitted."""
    t=date.fromisoformat(cutoff)
    if evidence.get('review_status')!='reviewed' or evidence.get('source_role')!='contemporaneous':
        return False,'not_reviewed_contemporaneous'
    for key in ('record_time','edition_time'):
        x=interval(evidence.get(key))
        if x is None or x[1]>=t:
            return False,key+'_unknown_or_not_prior'
    if evidence.get('event_time') is not None and interval(evidence['event_time'])[1]>=t:
        return False,'event_not_prior'
    if availability.get('evidence_id')!=evidence['id'] or availability.get('actor_id')!=actor or availability.get('review_status')!='reviewed' or not availability.get('proof_ids'):
        return False,'actor_access_unproven'
    x=interval(availability.get('available_time'))
    if x is None or x[1]>=t:
        return False,'availability_unknown_or_not_prior'
    if x[0]<max(interval(evidence[k])[1] for k in ('record_time','edition_time')):
        return False,'availability_precedes_version'
    return True,'admitted'


def validate_ledger(ledger, locators):
    def index(rows):
        out={r['id']:r for r in rows}
        if len(out)!=len(rows): raise ValueError('duplicate ID')
        return out
    ev=index(ledger['evidence']); claims=index(ledger['claims']); actors=index(ledger['actors'])
    for e in ev.values():
        if e['locator_id'] not in locators: raise ValueError('dangling locator')
        for key in ('event_time','record_time','edition_time'): interval(e.get(key))
    for a in ledger['availability']:
        if a['actor_id'] not in actors or a['evidence_id'] not in ev or any(p not in ev for p in a['proof_ids']): raise ValueError('dangling availability')
        if a['evidence_id'] in a['proof_ids']: raise ValueError('self-proving access')
        interval(a.get('available_time'))
        if a['review_status']=='reviewed' and (not a['proof_ids'] or any(ev[p]['review_status']!='reviewed' or ev[p]['source_role']!='contemporaneous' for p in a['proof_ids'])): raise ValueError('unreviewed access proof')
    for c in claims.values():
        for role in ('supports','contradicts','contextualizes'):
            if any(e not in ev for e in c[role]): raise ValueError('dangling evidence')
        if c['review_status']!='draft': raise ValueError('kernel has no independent review workflow')
    return True


def query(ledger, locators, actor, cutoff):
    validate_ledger(ledger,locators)
    if actor not in {a['id'] for a in ledger['actors']}: raise ValueError('unknown actor')
    ev={e['id']:e for e in ledger['evidence']}
    out=[]
    for e in ev.values():
        results=[]
        for a in ledger['availability']:
            if a['evidence_id']!=e['id'] or a['actor_id']!=actor: continue
            ok,why=t0(e,a,actor,cutoff)
            if ok:
                t=date.fromisoformat(cutoff)
                if any(any(interval(ev[p].get(k)) is None or interval(ev[p][k])[1]>=t for k in ('record_time','edition_time')) for p in a['proof_ids']): ok,why=False,'access_proof_not_prior'
            results.append((ok,why))
        admitted=any(ok for ok,_ in results)
        out.append(dict(evidence_id=e['id'],admitted=admitted,reasons=sorted({why for _,why in results}) if results else ['no_actor_access_record']))
    return out


