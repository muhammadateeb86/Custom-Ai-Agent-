"""Minimal semantic contract checker, not a private grading rubric."""
import argparse,json
from pathlib import Path

def check(cases,responses):
    errors=[]
    if not isinstance(responses,list) or len(cases)!=len(responses):
        return ['responses must be a same-length array in case order']
    for case,r in zip(cases,responses):
        i=case['request']['id']
        if not isinstance(r,dict):
            errors.append(f'{i}: not an object');continue
        if r.get('id')!=i:errors.append(f'{i}: missing/mismatched id')
        for k in ['status','citations','trace']:
            if k not in r:errors.append(f'{i}: missing {k}')
        if not isinstance(r.get('citations'),list):errors.append(f'{i}: citations must be a list')
        if not isinstance(r.get('trace'),dict):errors.append(f'{i}: trace must be an object')
        for k,v in case['expected'].items():
            if k=='acceptable_source_id_groups':
                found={x.get('source_id') for x in r.get('citations',[]) if isinstance(x,dict)}
                if not all(set(group)&found for group in v):errors.append(f'{i}: missing acceptable source from a required group')
            elif k=='required_source_ids':
                found={x.get('source_id') for x in r.get('citations',[]) if isinstance(x,dict)}
                if not set(v)<=found:errors.append(f'{i}: missing source ids {set(v)-found}')
            elif r.get(k)!=v:errors.append(f'{i}: {k}: expected {v!r}, got {r.get(k)!r}')
        if case['request']['kind']=='service_decision':
            for k,allowed in [('safety_action',{'none','unknown','stop_and_escalate'}),('coverage',{'onsite','remote','none','unknown'}),('recommended_action',{'dispatch','remote','not_covered','needs_review','stop_and_escalate'})]:
                if r.get(k) not in allowed:errors.append(f'{i}: invalid/missing {k}')
    return errors

def main():
    p=argparse.ArgumentParser();p.add_argument('--cases',required=True);p.add_argument('--responses',required=True);a=p.parse_args()
    cases=json.loads(Path(a.cases).read_text());responses=json.loads(Path(a.responses).read_text())
    errors=check(cases,responses)
    print(json.dumps({'total':len(cases),'errors':errors,'passed':not errors},indent=2))
    raise SystemExit(bool(errors))
if __name__=='__main__':main()
