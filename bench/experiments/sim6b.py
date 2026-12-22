import sys,pickle,statistics; sys.path.insert(0,"/home/user/exp")
from lab import qs_all,retrieval_metrics,build,boot
def main():
    qs=qs_all(); D=pickle.load(open("/home/user/exp/lab6.pkl","rb"))
    store=build(None,512,64,"s512"); chunks={c.chunk_id:c for c in store.all_chunks()}
    rel={q.id:{c:retrieval_metrics([chunks[c]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in D[q.id]["fused"]} for q in qs}
    agree=lambda d: d["va"] and d["bb"] and d["va"][0]==d["bb"][0]
    def order(qid,N,w,skip):
        d=D[qid]; fused=d["fused"]
        if N==0 or (skip and agree(d)): return fused
        sc=d["scores"][:N]; mu=statistics.mean(sc); sd=statistics.pstdev(sc) or 1.0
        tot=[(sc[i]-mu)/sd - w*i/max(1,N-1) for i in range(N)]
        o=sorted(range(N),key=lambda i:(-tot[i],i)); return [fused[i] for i in o]+fused[N:]
    def ev(N,w,skip):
        r={}
        for q in qs:
            hit=rr=0
            for i,c in enumerate(order(q.id,N,w,skip)[:5],1):
                if rel[q.id].get(c): hit=1;rr=1/i;break
            r[q.id]=(float(hit),rr)
        return r
    base=ev(0,0,False); print(f"RRF only (weighted): Hit={sum(v[0] for v in base.values())/96:.3f} MRR={sum(v[1] for v in base.values())/96:.3f}")
    skipfrac=lambda: sum(agree(D[q.id]) for q in qs)/96
    print(f"vector#1 == bm25#1 for {skipfrac():.0%} of queries")
    for N,w,skip in ((4,1.0,True),(4,1.0,False),(6,2.0,True),(6,2.0,False),(8,2.0,True),(8,4.0,True),(10,4.0,True),(10,4.0,False)):
        r=ev(N,w,skip); h=sum(v[0] for v in r.values())/96; m=sum(v[1] for v in r.values())/96
        d,lo,hi=boot(r,base); print(f"N={N:2d} w={w} skip={skip!s:5s} Hit={h:.3f} MRR={m:.3f} dMRR vs RRF-only {d:+.3f} [{lo:+.3f},{hi:+.3f}]")
if __name__=="__main__": main()
