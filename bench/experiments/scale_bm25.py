import sys,time,pickle,random; sys.path.insert(0,"/home/user/doc-understanding/src")
import numpy as np
from docu.bm25 import BM25Index
from docu.chunking import Chunk
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
q="Thời gian thử việc tối đa đối với công việc cần trình độ cao đẳng là bao nhiêu ngày"
rng=random.Random(0)
for n in (223,5000,20000,60000):
    chunks=[]
    for i in range(n):
        b=base[i%len(base)]; words=b.text.split(); rng.shuffle(words)  # vary content so IDF is realistic
        chunks.append(Chunk(f"c{i}","d",(" ".join(words[:300])),1,1,None,i))
    t=time.perf_counter(); idx=BM25Index.build(chunks); build=time.perf_counter()-t
    ts=[]
    for _ in range(5):
        t=time.perf_counter(); idx.search(q,50); ts.append((time.perf_counter()-t)*1000)
    print(f"n={n:6d}: build {build:6.1f}s  search p50 {sorted(ts)[2]:7.0f} ms",flush=True)
# exact vector search cost
for n,dim in ((100000,1024),(500000,1024)):
    m=np.random.rand(n,dim).astype(np.float32); qv=np.random.rand(dim).astype(np.float32)
    ts=[]
    for _ in range(5):
        t=time.perf_counter(); s=m@qv; top=np.argpartition(-s,50)[:50]; ts.append((time.perf_counter()-t)*1000)
    print(f"vector exact n={n}: p50 {sorted(ts)[2]:.0f} ms, matrix {m.nbytes/1e9:.1f} GB",flush=True); del m
