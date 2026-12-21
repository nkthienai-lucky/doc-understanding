import sys,time,pickle,random; sys.path.insert(0,"/home/user/doc-understanding/src")
import numpy as np
from docu.sparse import SparseBM25
from docu.chunking import Chunk
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values()); rng=random.Random(0)
idx=SparseBM25()
for d in range(2000):
    chunks=[]
    for i in range(100):
        b=base[(d*100+i)%len(base)]; w=b.text.split(); rng.shuffle(w); chunks.append(Chunk(f"d{d}:{i}",f"d{d}"," ".join(w[:120]),1,1,None,i))
    idx.add_block(f"d{d}",chunks)
keys=list(idx._blocks)
t=time.perf_counter(); terms=np.concatenate([idx._blocks[k].term_ids for k in keys]); print(f"concat {time.perf_counter()-t:.2f}s n={len(terms):,}")
t=time.perf_counter(); o=np.argsort(terms,kind="stable"); print(f"argsort stable (unsorted runs) {time.perf_counter()-t:.2f}s")
# presorted runs
pre=[]; 
for k in keys:
    b=idx._blocks[k]; oo=np.argsort(b.term_ids,kind="stable"); pre.append(b.term_ids[oo])
t=time.perf_counter(); terms2=np.concatenate(pre); o2=np.argsort(terms2,kind="stable"); print(f"argsort stable (2000 presorted runs) {time.perf_counter()-t:.2f}s")
t=time.perf_counter(); seg=idx._segment(keys); print(f"full _segment {time.perf_counter()-t:.2f}s")
