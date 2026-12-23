import sys,time,pickle,random,threading,json,os; sys.path.insert(0,"/home/user/doc-understanding/src"); sys.path.insert(0,"/home/user/doc-understanding")
import numpy as np,torch,uvicorn
torch.set_num_threads(4)
from concurrent.futures import ThreadPoolExecutor
from docu.chunking import Chunk
from docu.models import SentenceEmbedder,EMBED_MODEL
from docu.pipeline import DocumentRecord,HybridIndex,Retriever,RetrievalConfig
from docu.service import ServiceState,create_app,load_api_keys
from docu.ops import RateLimiter
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
base=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
rng=random.Random(0); nrng=np.random.default_rng(0)
N_DOCS=int(sys.argv[1]); PER=100
executor=ThreadPoolExecutor(1,initializer=lambda: torch.set_num_threads(4))
emb=executor.submit(lambda: SentenceEmbedder(EMBED_MODEL)).result()
idx=HybridIndex(); t0=time.perf_counter()
for d in range(N_DOCS):
    chunks=[]
    for i in range(PER):
        b=base[(d*PER+i)%len(base)]; w=b.text.split(); rng.shuffle(w)
        chunks.append(Chunk(f"d{d}:{i}",f"d{d}"," ".join(w[:120]),1,1,None,i))
    idx.add_document(DocumentRecord(f"d{d}","demo","v1"),chunks,nrng.standard_normal((PER,1024)).astype(np.float32))
print(f"built {len(idx)} chunks in {time.perf_counter()-t0:.0f}s",flush=True)
state=ServiceState(index=idx,retriever=Retriever(idx,emb,None,RetrievalConfig(cache_size=0)),api_keys=load_api_keys(json.dumps({"reader-key-0123456789abcdef":{"tenant":"demo"}})),executor=executor,limiter=RateLimiter(0,1))
server=uvicorn.Server(uvicorn.Config(create_app(state),host="127.0.0.1",port=8095,log_level="warning",access_log=False))
threading.Thread(target=server.run,daemon=True).start(); time.sleep(3)
from bench.service_load import run,report
qs=[json.loads(l) for l in open("/home/user/m1-questions.jsonl") if l.strip()]
qs=[q for q in qs if q.get("gold_spans")][:96]
run("http://127.0.0.1:8095","reader-key-0123456789abcdef",qs[:8],1,1)  # warm
for conc in (1,2,4,8):
    stats,wall=run("http://127.0.0.1:8095","reader-key-0123456789abcdef",qs,conc,3); r=report(stats,wall,conc)
    print(f"{len(idx):,} chunks, conc={conc}: {r['qps']:.1f} QPS p50={r['p50_ms']:.0f} p95={r['p95_ms']:.0f} ms errors={int(r['errors'])}",flush=True)
