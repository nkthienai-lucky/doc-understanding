import sys,time,pickle,random,statistics; sys.path.insert(0,"/home/user/doc-understanding/src")
import numpy as np
from docu.chunking import Chunk
from docu.pipeline import DocumentRecord,HybridIndex,Principal
from docu.bm25 import tokenize_vi
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
rng=random.Random(0); nrng=np.random.default_rng(0)
idx=HybridIndex(); N=2000; PER=100
for d in range(N):
    chunks=[]
    for i in range(PER):
        b=base[(d*PER+i)%len(base)]; w=b.text.split(); rng.shuffle(w)
        chunks.append(Chunk(f"d{d}:{i}",f"d{d}"," ".join(w[:120]),1,1,None,i))
    idx.add_document(DocumentRecord(f"d{d}","t","v1"),chunks,nrng.standard_normal((PER,1024)).astype(np.float32))
q="Thời gian thử việc tối đa đối với công việc cần trình độ cao đẳng là bao nhiêu ngày"
who=Principal("t"); allowed=idx.allowed_docs(who); qv=nrng.standard_normal(1024).tolist()
idx.search_vector(qv,50,allowed); idx.search_bm25(q,50,allowed)
def t(f,n=7):
    ts=[]
    for _ in range(n):
        s=time.perf_counter(); f(); ts.append((time.perf_counter()-s)*1000)
    return statistics.median(ts)
print(f"chunks={len(idx):,}")
print(f"vector search        {t(lambda: idx.search_vector(qv,50,allowed)):6.1f} ms")
print(f"  row mask only      {t(lambda: idx._row_mask(allowed)):6.1f} ms")
print(f"bm25 search          {t(lambda: idx.search_bm25(q,50,allowed)):6.1f} ms")
print(f"  scores() dense     {t(lambda: idx._bm25.scores(q)):6.1f} ms")
toks=tokenize_vi(q); print("query tokens",len(toks))
seg=idx._bm25._segments()[0]; vocab=idx._bm25._vocab
dfs=sorted(((seg.indptr[vocab[x]+1]-seg.indptr[vocab[x]]),x) for x in toks if x in vocab); print("posting lengths (top 6):",dfs[-6:])
