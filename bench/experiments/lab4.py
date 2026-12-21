import sys,pickle,statistics; sys.path.insert(0,"/home/user/exp")
from lab import *
def main():
    qs=qs_all(); emb=Emb(False); store=build(emb,512,64,"s512")
    base=pickle.load(open("/home/user/exp/lab1.pkl","rb")); r0=base[(512,0)]; r6=base[(512,6)]
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    feats={}
    for q in qs:
        va=[h.chunk.chunk_id for h in v50.retrieve(q.text)]; bb=[c for c,_ in bm.search_filtered(q.text,50,None)]
        fused=hy.retrieve(q.text)
        sc=[h.score for h in fused[:3]]
        feats[q.id]=dict(agree=(va[0]==bb[0]), top3_overlap=len(set(va[:3])&set(bb[:3])), margin=(sc[0]-sc[1])/sc[0])
    print("rule: skip rerank when vector#1 == bm25#1")
    for name,rule in (("agree",lambda f:f["agree"]),("agree|overlap>=2",lambda f:f["agree"] or f["top3_overlap"]>=2),("margin>0.15",lambda f:f["margin"]>0.15),("margin>0.25",lambda f:f["margin"]>0.25)):
        skip=[q.id for q in qs if rule(feats[q.id])]; comb={q.id:(r0 if q.id in skip else r6)[q.id] for q in qs}
        n=len(qs); h=sum(v[0] for v in comb.values())/n; m=sum(v[1] for v in comb.values())/n
        sk_h=sum(r0[k][0] for k in skip)/max(1,len(skip)); sk_m=sum(r0[k][1] for k in skip)/max(1,len(skip)); sk6=sum(r6[k][1] for k in skip)/max(1,len(skip))
        d,lo,hi=boot(comb,r6)
        print(f"{name:20s} skip={len(skip)}/{n} ({len(skip)/n:.0%}) | Hit@5={h:.3f} MRR@5={m:.3f} (always-rerank 0.885/0.781; dMRR={d:+.3f} CI[{lo:+.3f},{hi:+.3f}]) | on skipped: MRR no-rerank={sk_m:.3f} vs rerank={sk6:.3f}")
if __name__=="__main__": main()
