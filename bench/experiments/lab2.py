import sys,pickle,collections; sys.path.insert(0,"/home/user/exp")
from lab import *
def main():
    qs=qs_all(); ce=reranker(); base=pickle.load(open("/home/user/exp/lab1.pkl","rb"))
    emb=Emb(True); store=build(emb,512,64,"s512acc"); c,t=coverage(qs,store); print("accents store",len(store.all_chunks()),"cov",c,t,flush=True)
    for N in (0,6):
        res,lat=evaluate(store,emb,qs,ce,N); summ(res,lat,f"accents size512 N={N}")
        d,lo,hi=boot(res,base[(512,N)]); print(f"   vs stripped-accents same N: dMRR={d:+.3f} CI[{lo:+.3f},{hi:+.3f}]",flush=True)
        pickle.dump(res,open(f"/home/user/exp/lab2_acc_N{N}.pkl","wb"))
    # failure analysis on the stripped baseline N=6
    cat={q.id:q.category for q in qs}; r=base[(512,6)]
    miss=[k for k,v in r.items() if v[0]==0]; print("misses N=6:",len(miss),collections.Counter(cat[k] for k in miss))
    allc=collections.Counter(cat.values()); print("by category n:",dict(allc))
    # rank of gold within RRF top-50 for misses
    emb0=Emb(False); st=build(emb0,512,64,"s512")
    v50=VectorRetriever(st,emb0,top_k=50); bm=BM25Index.from_store(st); hy=HybridRetriever(v50,bm,st,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    for q in qs:
        if q.id in miss:
            hits=hy.retrieve(q.text); rank=next((i+1 for i,h in enumerate(hits) if retrieval_metrics([h.chunk],q.gold_pages,q.gold_spans,1).reciprocal_rank>0),None)
            print(f"  {q.id} [{q.category}] gold RRF rank={rank} | {q.text[:90]}")
if __name__=="__main__": main()
