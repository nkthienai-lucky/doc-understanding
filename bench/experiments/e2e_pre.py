import sys,time,pickle,statistics,torch,json
sys.path.insert(0,"/home/user/doc-understanding"); sys.path.insert(0,"/home/user/exp")
torch.set_num_threads(4)
from pathlib import Path
from bench.docs_qa_baseline import InMemoryStore,DOCS_QA_RRF_K
from docsqa.bm25 import BM25Index
from docsqa.chunking import chunk_blocks
from docsqa.corpus import doc_id_from_bytes
from docsqa.embedding import OllamaEmbedder
from docsqa.eval.dataset import load_questions
from docsqa.eval.metrics import retrieval_metrics
from docsqa.parse import parse_pdf
from docsqa.retrieval import HybridRetriever,VectorRetriever,canonical_text
from docsqa.store import Hit
from sentence_transformers import CrossEncoder
NAME="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"; N=int(sys.argv[1]) if len(sys.argv)>1 else 8
V=Path("/home/user/exp/store.pkl")
def main():
    emb=OllamaEmbedder(host="http://127.0.0.1:11434",model="qwen3-embedding:0.6b",query_instruction="Given a web search query, retrieve relevant passages",timeout=900)
    store=InMemoryStore(lambda c,s:Hit(chunk=c,score=s))
    if V.exists():
        for did,name,ch,vec in pickle.load(V.open("rb")): store.add_document(did,name,ch,vec)
    else:
        keep=[]
        for pdf in sorted(Path("/home/user/corpus-m1").glob("*.pdf")):
            did=doc_id_from_bytes(pdf.read_bytes()); b=parse_pdf(pdf,max_pages=1000,timeout_s=3600)
            ch=chunk_blocks(b,doc_id=did,size=512,overlap=64,count_tokens=lambda t:len(t.split()))
            vec=emb.embed_documents([canonical_text(c.text) for c in ch]); store.add_document(did,pdf.name,ch,vec); keep.append((did,pdf.name,ch,vec))
        pickle.dump(keep,V.open("wb"))
    qs=[q for q in load_questions(Path("/home/user/m1-questions.jsonl")) if q.split=="dev" and q.category!="out_of_scope"]
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    ce=CrossEncoder(NAME,device="cpu",max_length=512); ce.model.to(torch.bfloat16)
    import os
    PRE=os.environ.get("PRE")=="1"
    memo={}
    if PRE:
        orig=emb.embed_query
        def f(t):
            if t not in memo: memo[t]=orig(t)
            return memo[t]
        emb.embed_query=f
    def retrieve(text):
        t0=time.perf_counter(); hits=hy.retrieve(text); t1=time.perf_counter()
        c=[h.chunk for h in hits[:N]]
        if N: sc=ce.predict([(text,x.text) for x in c],batch_size=16); order=sorted(range(len(c)),key=lambda i:(-float(sc[i]),i)); c=[c[i] for i in order]
        t2=time.perf_counter(); return c[:5],(t1-t0)*1000,(t2-t1)*1000,(t2-t0)*1000
    for q in (qs if PRE else qs[:6]): retrieve(q.text)
    tot=[];ret=[];rr=[];hit=mrr=0
    for q in qs:
        best=None
        for _ in range(2):
            r=retrieve(q.text)
            if best is None or r[3]<best[3]: best=r
        c,a,b,t=best; ret.append(a);rr.append(b);tot.append(t)
        s=retrieval_metrics(c,q.gold_pages,q.gold_spans,5); hit+=s.reciprocal_rank>0; mrr+=s.reciprocal_rank
    p=lambda v,x:sorted(v)[int(round(x*(len(v)-1)))]
    print(f"E2E pre={PRE} N={N}: Hit@5={hit/len(qs):.3f} MRR@5={mrr/len(qs):.3f} | retrieve(embed+vec+bm25+rrf) p50={statistics.median(ret):.0f} p95={p(ret,.95):.0f} ms | rerank p50={statistics.median(rr):.0f} p95={p(rr,.95):.0f} ms | TOTAL p50={statistics.median(tot):.0f} p95={p(tot,.95):.0f} ms ({len(qs)} q)",flush=True)
if __name__=="__main__": main()
