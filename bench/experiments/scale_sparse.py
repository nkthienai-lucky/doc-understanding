import sys,time,pickle,random; sys.path.insert(0,"/home/user/doc-understanding/src")
import numpy as np
from docu.sparse import SparseBM25
from docu.bm25 import BM25Index
from docu.chunking import Chunk
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
q="Thời gian thử việc tối đa đối với công việc cần trình độ cao đẳng là bao nhiêu ngày"
rng=random.Random(0)
def corpus(n):
    out=[]
    for i in range(n):
        b=base[i%len(base)]; words=b.text.split(); rng.shuffle(words)
        out.append(Chunk(f"c{i}","d"," ".join(words[:300]),1,1,None,i))
    return out
for n in (223,5000,20000,60000,200000):
    chunks=corpus(n)
    t=time.perf_counter(); idx=SparseBM25(); idx.add_block("d",chunks); idx._build(); build=time.perf_counter()-t
    ts=[]
    for _ in range(7):
        t=time.perf_counter(); idx.search(q,50); ts.append((time.perf_counter()-t)*1000)
    mask=np.ones(n,dtype=bool); mask[: n//2]=False
    t2=[]
    for _ in range(7):
        t=time.perf_counter(); idx.search(q,50,mask); t2.append((time.perf_counter()-t)*1000)
    print(f"n={n:7d}: build+index {build:6.1f}s | search p50 {sorted(ts)[3]:6.1f} ms | with ACL mask {sorted(t2)[3]:6.1f} ms",flush=True)
