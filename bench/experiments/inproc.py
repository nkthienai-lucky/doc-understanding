import sys,time,pickle,statistics,torch,os
sys.path.insert(0,"/home/user/doc-understanding"); sys.path.insert(0,"/home/user/exp")
torch.set_num_threads(4)
from pathlib import Path
from bench.docs_qa_baseline import InMemoryStore,DOCS_QA_RRF_K
from docsqa.bm25 import BM25Index
from docsqa.eval.dataset import load_questions
from docsqa.eval.metrics import retrieval_metrics
from docsqa.retrieval import HybridRetriever,VectorRetriever,canonical_text
from docsqa.store import Hit
from sentence_transformers import CrossEncoder,SentenceTransformer
N=int(sys.argv[1]) if len(sys.argv)>1 else 6
INST="Instruct: Given a web search query, retrieve relevant passages\nQuery:"
class InProc:
    def __init__(s):
        s.m=SentenceTransformer("Qwen/Qwen3-Embedding-0.6B",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); s.m.max_seq_length=1024
    def _n(s,v):
        v=v.float().numpy(); v=v/ (abs(v).max(axis=1,keepdims=True)); v=v/((v**2).sum(axis=1,keepdims=True)**.5); return v.tolist()
    def embed_documents(s,texts): return s._n(s.m.encode(texts,batch_size=8,convert_to_tensor=True))
    def embed_query(s,q): return s._n(s.m.encode([f"{INST}{q}"],convert_to_tensor=True))[0]
def main():
    emb=InProc(); store=InMemoryStore(lambda c,s:Hit(chunk=c,score=s))
    t=time.time()
    for did,name,ch,_ in pickle.load(open("/home/user/exp/store.pkl","rb")):
        store.add_document(did,name,ch,emb.embed_documents([canonical_text(c.text) for c in ch]))
    print("embed docs s",round(time.time()-t),flush=True)
    qs=[q for q in load_questions(Path("/home/user/m1-questions.jsonl")) if q.split=="dev" and q.category!="out_of_scope"]
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    ce=CrossEncoder("cross-encoder/mmarco-mMiniLMv2-L12-H384-v1",device="cpu",max_length=512); ce.model.to(torch.bfloat16)
    def retrieve(text):
        t0=time.perf_counter(); hits=hy.retrieve(text); t1=time.perf_counter()
        c=[h.chunk for h in hits[:(N if N else 5)]]
        if N: sc=ce.predict([(text,x.text) for x in c],batch_size=16); o=sorted(range(len(c)),key=lambda i:(-float(sc[i]),i)); c=[c[i] for i in o]
        t2=time.perf_counter(); return c[:5],(t1-t0)*1000,(t2-t1)*1000,(t2-t0)*1000
    for q in qs[:6]: retrieve(q.text)
    for n_,lab in ((0,"no rerank"),(N,f"rerank N={N}")):
        globals()["N"]=n_; tot=[];ret=[];rr=[];hit=mrr=0
        for q in qs:
            best=None
            for _ in range(2):
                r=retrieve(q.text)
                if best is None or r[3]<best[3]: best=r
            c,a,b,tt=best; ret.append(a);rr.append(b);tot.append(tt)
            s=retrieval_metrics(c,q.gold_pages,q.gold_spans,5); hit+=s.reciprocal_rank>0; mrr+=s.reciprocal_rank
        p=lambda v,x:sorted(v)[int(round(x*(len(v)-1)))]
        print(f"INPROC {lab}: Hit@5={hit/len(qs):.3f} MRR@5={mrr/len(qs):.3f} | retrieve p50={statistics.median(ret):.0f} p95={p(ret,.95):.0f} | rerank p50={statistics.median(rr):.0f} p95={p(rr,.95):.0f} | TOTAL p50={statistics.median(tot):.0f} p95={p(tot,.95):.0f} ms",flush=True)
if __name__=="__main__": main()
