"""Lab: cached Docling blocks -> variants (chunking/accents) -> in-proc embed -> RRF -> rerank; per-question results for paired bootstrap."""
import sys,time,pickle,statistics,random,torch,re,unicodedata
sys.path.insert(0,"/home/user/doc-understanding"); sys.path.insert(0,"/home/user/exp")
torch.set_num_threads(4)
from pathlib import Path
from bench.docs_qa_baseline import InMemoryStore,DOCS_QA_RRF_K
from docsqa.bm25 import BM25Index
from docsqa.chunking import chunk_blocks
from docsqa.corpus import doc_id_from_bytes,strip_accents
from docsqa.eval.dataset import load_questions
from docsqa.eval.metrics import retrieval_metrics
from docsqa.parse import parse_pdf
from docsqa.retrieval import HybridRetriever,VectorRetriever,canonical_text
from docsqa.store import Hit
from sentence_transformers import CrossEncoder,SentenceTransformer
B=Path("/home/user/exp/blocks.pkl")
INST="Instruct: Given a web search query, retrieve relevant passages\nQuery:"
def blocks():
    if B.exists(): return pickle.load(B.open("rb"))
    out=[]
    for pdf in sorted(Path("/home/user/corpus-m1").glob("*.pdf")):
        out.append((doc_id_from_bytes(pdf.read_bytes()),pdf.name,parse_pdf(pdf,max_pages=1000,timeout_s=3600)))
    pickle.dump(out,B.open("wb")); return out
class Emb:
    def __init__(s,accents=False):
        s.m=SentenceTransformer("Qwen/Qwen3-Embedding-0.6B",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); s.m.max_seq_length=1024; s.accents=accents
    def _n(s,v):
        v=v.float().numpy(); v=v/abs(v).max(axis=1,keepdims=True); v=v/((v**2).sum(axis=1,keepdims=True)**.5); return v.tolist()
    def prep(s,t): return unicodedata.normalize("NFC",re.sub(r"\s+"," ",t)) if s.accents else canonical_text(t)
    def embed_documents(s,texts): return s._n(s.m.encode([s.prep(t) for t in texts],batch_size=8,convert_to_tensor=True))
    def embed_query(s,q): return s._n(s.m.encode([f"{INST}{s.prep(q)}"],convert_to_tensor=True))[0]
def qs_all(): return [q for q in load_questions(Path("/home/user/m1-questions.jsonl")) if q.split=="dev" and q.category!="out_of_scope"]
def build(emb,size,overlap,cache_key=None):
    store=InMemoryStore(lambda c,s:Hit(chunk=c,score=s)); allc=[]
    k=Path(f"/home/user/exp/vec_{cache_key}.pkl") if cache_key else None
    cached=pickle.load(k.open("rb")) if k and k.exists() else None
    for did,name,bl in blocks():
        ch=chunk_blocks(bl,doc_id=did,size=size,overlap=overlap,count_tokens=lambda t:len(t.split()))
        vec=cached[did] if cached else emb.embed_documents([c.text for c in ch])
        store.add_document(did,name,ch,vec); allc.append((did,vec))
    if k and not cached: pickle.dump(dict(allc),k.open("wb"))
    return store
def coverage(qs,store):
    texts=[c.text.casefold() for c in store.all_chunks()]; t=c=0
    for q in qs:
        for s in q.gold_spans: t+=1; c+=any(s.casefold() in x for x in texts)
    return c,t
def evaluate(store,emb,qs,ce,N,reps=1):
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    res={}; lat=[]
    for q in qs[:4]: hy.retrieve(q.text)
    for q in qs:
        best=None
        for _ in range(reps):
            t0=time.perf_counter(); hits=hy.retrieve(q.text); c=[h.chunk for h in hits[:(N or 5)]]
            if N and ce: sc=ce.predict([(q.text,x.text) for x in c],batch_size=16); o=sorted(range(len(c)),key=lambda i:(-float(sc[i]),i)); c=[c[i] for i in o]
            t=(time.perf_counter()-t0)*1000
            if best is None or t<best[1]: best=(c[:5],t)
        s=retrieval_metrics(best[0],q.gold_pages,q.gold_spans,5); res[q.id]=(float(s.reciprocal_rank>0),s.reciprocal_rank); lat.append(best[1])
    return res,lat
def summ(res,lat,label):
    n=len(res); h=sum(v[0] for v in res.values())/n; m=sum(v[1] for v in res.values())/n
    p=lambda v,x:sorted(v)[int(round(x*(len(v)-1)))]
    print(f"{label:44s} Hit@5={h:.3f} MRR@5={m:.3f} total p50={statistics.median(lat):.0f} p95={p(lat,.95):.0f} ms",flush=True)
def boot(a,b,idx=1,n=4000,seed=0):
    """paired bootstrap on metric idx: mean(a-b) and 95% CI"""
    ks=list(a); d=[a[k][idx]-b[k][idx] for k in ks]; r=random.Random(seed); ms=[]
    for _ in range(n): ms.append(sum(d[r.randrange(len(d))] for _ in d)/len(d))
    ms.sort(); return sum(d)/len(d),ms[int(.025*n)],ms[int(.975*n)]
def reranker():
    ce=CrossEncoder("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",device="cpu",max_length=512); ce.model.to(torch.bfloat16); ce.predict([("a","b")]*8,batch_size=8); return ce
