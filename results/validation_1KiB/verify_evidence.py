"""Validate saved SHADE measurements with Python 3. This check does not need the datasets."""
from pathlib import Path
import re,json,hashlib
from statistics import median
from decimal import Decimal
root=Path(__file__).resolve().parent
def load(f): return json.loads((root/f).read_text(),parse_float=Decimal)
p=load('primary/results.json')
d=load('audit/results.json')
assert __debug__
assert [p[x] for x in ('S','L','body_bytes_per_record','rho','frame_header_bytes','workers')]==[32768,2048,1024,41616,68,4]
assert p['exe_sha256']==(root/'source-sha256.txt').read_text().split()[0]
assert all(p[x]==d[x] for x in p if x not in {'exe_sha256','cases'})
assert p['exe_sha256']!=d['exe_sha256']
for name,overlap in [('max_overlap',2048),('disjoint',0)]:
    c=p['cases'][name]; a=d['cases'][name]
    assert c['overlap']==overlap and c['expected']==32768-overlap
    assert all(a[key]==c[key] for key in c if key not in {'trials','medians'})
    for variant,case,n in [('primary',c,3),('audit',a,1)]:
        assert len(case['trials'])==n
        for i,r in enumerate(case['trials'],1):
            text=(root/variant/name/f'trial{i}.log').read_text()
            assert 'RAG_SHADE_WORKERS 4' in text
            h,k,b1,b2=re.findall(r'^RAG_SHADE (\S+) (\S+) (\d+) (\d+)$',text,re.M)[0]
            assert (Decimal(h),Decimal(k),int(b1),int(b2))==tuple(r[f] for f in ('setup_s','online_s','setup_bytes','online_bytes'))
            assert Decimal(h)+Decimal(k)==r['end_to_end_s']
            assert r['count']==case['expected'] and r['body_bytes']==r['count']*1024
            assert case['expected_sha256']==r['canonical_output_sha256'] and r['exact_payload_and_key_match'] is True
            assert all(r[field]==0 for field in ('missing','extra','duplicate_output','repository_records_returned'))
            assert r['total_bytes']==int(b1)+int(b2)==48239429
            if variant=='audit':
                phases={k:(int(v),int(w)) for k,v,w in re.findall(r'^PHASE (\w+) (\d+) (\d+)$',text,re.M)}
                assert set(phases)=={'setup','ciphertexts','ot','records'}
                assert sum(phases['setup'])==r['setup_bytes'] and sum(sum(t) for t in phases.values())==r['total_bytes']
                assert 'FRAMES 41616 1092 68' in text
                assert sum(phases['records'])==p['rho']*(p['body_bytes_per_record']+p['frame_header_bytes'])+8
                assert {key:sum(v) for key,v in phases.items()}==dict(setup=89584,ciphertexts=1331744,ot=1373421,records=45444680)
                print(name, 'by phase [aggregator, contributor]',phases)
        for key,x in case['medians'].items(): assert median(r[key] for r in case['trials'])==x
    print(name,'recovered',c['expected'],'records, medians',c['medians'])
print('PASS: 6 unmodified runs and 2 instrumented checks. Raw records are not included. Rerun validate.py to repeat byte-for-byte validation.')
