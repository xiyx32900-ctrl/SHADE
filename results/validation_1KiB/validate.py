"""Fixed 1 KiB body check for SHADE's Fig. 7 binary. Requires Python 3 and pyarrow."""
import hashlib, io, json, os, random, re, subprocess, sys, time
from pathlib import Path
from statistics import median
from itertools import islice
import pyarrow.parquet as pq

base, exe, dest = (Path(arg).resolve() for arg in sys.argv[1:4])
trials = int(sys.argv[4]) if len(sys.argv) > 4 else 3
if not __debug__: raise RuntimeError('Verification requires assertions')
dest.mkdir(exist_ok=False)
S, L, W = 32768, 2048, 1024
assert len(os.sched_getaffinity(0))==4

def sha(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(2**20),b''): h.update(b)
    return h.hexdigest()

def token(b):
    return hashlib.sha256(' '.join(b.decode('utf-8').split()).lower().encode()).hexdigest()

def eligible(rows, exclude, n):
    table={}
    for t in rows:
        if not t or not t.strip(): continue
        b=t.encode('utf-8')
        if len(b)>W: continue
        k=token(b)
        if k not in exclude and k not in table: table[k]=b
        if len(table)==n: break
    assert len(table)==n
    return table

def digest(table):
    h=hashlib.sha256()
    for k in sorted(table): h.update(k.encode()+table[k])
    return h.hexdigest()

def dump(p,x):
    p.write_text(json.dumps(x,indent=2)+'\n')

def check(p,expected,repo):
    observed={}
    with open(p,'rb') as stream:
        for row in stream:
            k,v=row.rstrip(b'\n').split(b'\t')
            k=k.decode('ascii'); data=bytes.fromhex(v.decode('ascii'))
            if k in observed or k in repo or k not in expected or len(data)!=W or data!=expected[k] or token(data)!=k:
                raise ValueError('Incorrect, repeated, or previously held output')
            observed[k]=data
    assert observed==expected
    return {'count':len(observed),'body_bytes':sum(map(len,observed.values())),
            'canonical_output_sha256':digest(observed),'exact_payload_and_key_match':True,
            'missing':0,'extra':0,'duplicate_output':0,'repository_records_returned':0}

def msmarco():
    for batch in pq.ParquetFile(base/'msmarco.parquet').iter_batches(batch_size=4096,columns=['text']):
        yield from batch.column(0).to_pylist()
repo=eligible(msmarco(),{},L)
with open(base/'fiqa.jsonl',encoding='utf-8') as f:
    fiqa=eligible((json.loads(line)['text'] for line in f),repo,S)
meta={'exe_sha256':sha(exe),'cpu_ids':sorted(os.sched_getaffinity(0)),'workers':4,'S':S,'L':L,'body_bytes_per_record':W,
      'msmarco_sha256':sha(base/'msmarco.parquet'),'fiqa_jsonl_sha256':sha(base/'fiqa.jsonl'),
      'input_spec':'Full nonempty UTF-8 texts fitting in 1024 bytes, right-padded with ASCII spaces. SHA-256 on lowercased whitespace-normalized text. Deterministic order after seeded shuffle.',
      'rho':(127*S+99)//100,'frame_header_bytes':68,'cases':{}}
assert meta['rho']==41616 and trials>=1
dump(dest/'results.json',meta)
for tag,overlap in [('max_overlap',L),('disjoint',0)]:
    folder=dest/tag
    folder.mkdir()
    rows=list(islice(fiqa.items(),S-overlap))+list(islice(repo.items(),overlap))
    random.Random(20261215).shuffle(rows)
    padded={k:b.ljust(W,b' ') for k,b in rows}
    assert len(padded)==S and len(repo.keys() & padded.keys())==overlap
    assert all(len(b)==W and token(b)==k for k,b in padded.items())
    assert len({k[:32] for k in (repo.keys()|padded.keys())})==len(repo.keys()|padded.keys())
    expected={k:v for k,v in padded.items() if k not in repo}
    assert len(expected)==S-overlap
    r,c,m=(folder/n for n in ['repository.csv','contributor.csv','payloads.tsv'])
    r.write_text(''.join(k+'\n' for k in repo))
    c.write_text(''.join(k+'\n' for k in padded))
    with m.open('w') as f:
        for k,b in padded.items(): f.write(k+'\t'+b.hex()+'\n')
    assert sha(r)=='0ff28fff923c821886de86ee00c7852a7db90358ac9f4b7750ddd106d1dddcfc'
    a={'overlap':overlap,'expected':len(expected),'expected_sha256':digest(expected),
       'fiqa_records':S-overlap,'copied_ms_marco_records':overlap,
       'unpadded_novel_text_bytes':sum(len(b) for k,b in rows if k not in repo),
       'repository_sha256':sha(r),'contributor_sha256':sha(c),'payload_input_sha256':sha(m),'trials':[]}
    meta['cases'][tag]=a
    print('READY',tag,len(expected),flush=True)
    for i in range(1,trials+1):
        dst=folder/('out%d.tsv'%i)
        args=[exe,'-shade_rag','-repository',r,'-contributor',c,'-payloads',m,'-output',dst,'-nt','4']
        log=folder/('trial%d.log'%i)
        with log.open('wb') as f:
            subprocess.run(args,stdout=f,stderr=subprocess.STDOUT,timeout=400,check=True)
        data=log.read_text()
        assert 'RAG_SHADE_WORKERS 4' in data
        setup,online,b0,b1=re.findall(r'^RAG_SHADE (\S+) (\S+) (\d+) (\d+)\s*$',data,re.M)[0]
        result=check(dst,expected,repo)
        assert result['canonical_output_sha256']==a['expected_sha256']
        result.update(trial=i,setup_s=float(setup),online_s=float(online),end_to_end_s=round(float(setup)+float(online),9),
                      setup_bytes=int(b0),online_bytes=int(b1),total_bytes=int(b0)+int(b1))
        print(tag,i,setup,online,b0,b1,result['count'],'VERIFIED',flush=True)
        a['trials'].append(result)
        dump(dest/'results.json',meta)
    a['medians']={k:median(t[k] for t in a['trials']) for k in ('setup_s','online_s','end_to_end_s','setup_bytes','online_bytes','total_bytes')}
    dump(dest/'results.json',meta)
print('DONE',flush=True)
