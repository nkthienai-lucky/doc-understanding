import sys,time,pickle,random,statistics; sys.path.insert(0,"/home/user/doc-understanding/src")
import numpy as np
from docu.chunking import Chunk
from docu.pipeline import DocumentRecord,HybridIndex,Principal,RetrievalConfig,Retriever
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
rng=random.Random(0); nrng=np.random.default_rng(0)
class Emb:
    def embed_query(self,q): return nrng.standard_normal(1024).tolist()
    def embed_documents(self,t): return [nrng.standard_normal(1024).tolist() for _ in t]
N_DOCS=int(sys.argv[1]); PER=int(sys.argv[2])
idx=HybridIndex(); t0=time.perf_counter()
for d in range(N_DOCS):
    chunks=[]
    for i in range(PER):
        b=base[(d*PER+i)%len(base)]; w=b.text.split(); rng.shuffle(w)
        chunks.append(Chunk(f"d{d}:{i}",f"d{d}"," ".join(w[:120]),1,1,None,i))
    groups=frozenset({"g1"}) if d%3==0 else frozenset()
    idx.add_document(DocumentRecord(f"d{d}","t",f"v1",groups),chunks,nrng.standard_normal((PER,1024)).astype(np.float32))
print(f"built {len(idx)} chunks / {N_DOCS} docs in {time.perf_counter()-t0:.0f}s",flush=True)
ret=Retriever(idx,Emb(),None,RetrievalConfig(cache_size=0))
q="Thời gian thử việc tối đa đối với công việc cần trình độ cao đẳng là bao nhiêu ngày"
for who in (Principal("t"),Principal("t",frozenset({"g1"}))):
    ret.retrieve(q,who)  # warm: builds the matrix and postings
    ts=[];parts={"embed_query":[],"search":[]}
    for _ in range(9):
        t=time.perf_counter(); r=ret.retrieve(q,who); ts.append((time.perf_counter()-t)*1000)
        for k in parts: parts[k].append(r.stage_ms[k])
    print(f"groups={sorted(who.groups)}: total p50 {statistics.median(ts):.0f} ms | search {statistics.median(parts['search']):.0f} ms",flush=True)
t=time.perf_counter(); idx.index_version; print(f"index_version {1000*(time.perf_counter()-t):.1f} ms ; allowed_docs",end=" ")
t=time.perf_counter(); idx.allowed_docs(Principal("t")); print(f"{1000*(time.perf_counter()-t):.1f} ms")
for n in (1,2,3):
    t=time.perf_counter(); idx.add_document(DocumentRecord(f"new{n}","t","v1"),[Chunk(f"new{n}:{i}",f"new{n}","thử việc mới "*5,1,1,None,i) for i in range(100)],np.ones((100,1024),dtype=np.float32)); ts=time.perf_counter()-t; ret.retrieve(q,Principal("t")); print(f"add 100-chunk doc #{n}: add {ts*1000:.0f} ms, add+first query {(time.perf_counter()-t)*1000:.0f} ms",flush=True)
for victim in ("d5","d6","d7"):
    t=time.perf_counter(); idx.remove_document(victim); r=ret.retrieve(q,Principal("t")); print(f"soft-remove {victim} + first query: {(time.perf_counter()-t)*1000:.0f} ms (dead rows {idx._dead_rows})",flush=True)
t=time.perf_counter(); idx.compact(); c=time.perf_counter()-t; ret.retrieve(q,Principal("t")); print(f"explicit compact of {len(idx._dead_blocks) or 3} docs: {c:.1f} s; first query after {(time.perf_counter()-t-c)*1000:.0f} ms")
t=time.perf_counter(); idx.add_document(DocumentRecord("d9","t","v2"),[Chunk(f"d9:{i}","d9","thử việc thay thế "*6,1,1,None,i) for i in range(100)],np.ones((100,1024),dtype=np.float32)); ret.retrieve(q,Principal("t")); print(f"replace doc d9 (same id) + first query: {(time.perf_counter()-t)*1000:.0f} ms")
