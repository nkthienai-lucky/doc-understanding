import sys,pickle,time,json,statistics,torch
sys.path.insert(0,"/home/user/doc-understanding")
torch.set_num_threads(4)
from sentence_transformers import CrossEncoder
from docsqa.eval.metrics import retrieval_metrics
D=pickle.load(open("/home/user/exp/cache.pkl","rb")); QS=D["questions"]; CA=D["cands"]
def pct(v,q): v=sorted(v); return v[min(len(v)-1,int(round(q*(len(v)-1))))]
def score(order_by_q):
    h=r=0
    for q in QS:
        s=retrieval_metrics(order_by_q[q.id][:5],q.gold_pages,q.gold_spans,5); h+=s.reciprocal_rank>0; r+=s.reciprocal_rank
    return h/len(QS), r/len(QS)
def recall_at(n):
    return sum(any(retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in CA[q.id][:n]) for q in QS)/len(QS)
def run(model,N,text=lambda c:c.text,label=""):
    out={};lat=[]
    for q in QS:
        c=CA[q.id][:N]; pairs=[(q.text,text(x)) for x in c]
        t=time.perf_counter(); sc=model.predict(pairs,batch_size=16); lat.append((time.perf_counter()-t)*1000)
        order=sorted(range(len(c)),key=lambda i:(-float(sc[i]),i)); out[q.id]=[c[i] for i in order]
    h,m=score(out); print(f"{label:34s} N={N:<3d} Hit@5={h:.3f} MRR@5={m:.3f} rerank p50={statistics.median(lat):.0f}ms p95={pct(lat,.95):.0f}ms",flush=True)
    return h,m,lat
if __name__=="__main__":
    h,m=score({q.id:CA[q.id] for q in QS}); print(f"{'RRF only (no rerank)':34s} Hit@5={h:.3f} MRR@5={m:.3f}  ({len(QS)} q)")
    for n in (5,10,20,50): print(f"  RRF recall@{n} (ceiling for rerank over top-{n}) = {recall_at(n):.3f}",flush=True)
    for L in (256,512):
        m=CrossEncoder("BAAI/bge-reranker-v2-m3",device="cpu",max_length=L); m.model.to(torch.bfloat16)
        m.predict([("a","b")]*4,batch_size=4)
        for N in (5,10,20): run(m,N,label=f"bf16 len{L}")
