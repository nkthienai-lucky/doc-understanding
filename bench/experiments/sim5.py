import sys,pickle,math,statistics; sys.path.insert(0,"/home/user/exp")
from lab import qs_all,load_questions,retrieval_metrics,build,Emb,boot
def main():
    qs=qs_all(); D=pickle.load(open("/home/user/exp/lab5.pkl","rb"))
    store=build(None,512,64,"s512"); chunks={c.chunk_id:c for c in store.all_chunks()}
    rel={q.id:{c:retrieval_metrics([chunks[c]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in D[q.id]["fused"]} for q in qs}
    def evaluate(order_fn):
        res={}
        for q in qs:
            order=order_fn(q.id); hit=0;rr=0.0
            for i,c in enumerate(order[:5],1):
                if rel[q.id].get(c):
                    hit=1; rr=1/i; break
            res[q.id]=(float(hit),rr)
        return res
    def agree(d): return d["va"] and d["bb"] and d["va"][0]==d["bb"][0]
    def mk(N,w,skip=True,prior="rank"):
        def f(qid):
            d=D[qid]; fused=d["fused"][:N]
            if skip and agree(d): return d["fused"]
            sc=d["scores"][:N]; mu=statistics.mean(sc); sd=statistics.pstdev(sc) or 1.0
            z=[(s-mu)/sd for s in sc]
            tot=[z[i]-w*i/max(1,N-1) for i in range(len(fused))]  # rank prior: earlier fused rank is better
            o=sorted(range(len(fused)),key=lambda i:(-tot[i],i))
            return [fused[i] for i in o]+d["fused"][N:]
        return f
    base=evaluate(mk(6,0.0)); b_h=sum(v[0] for v in base.values())/96; b_m=sum(v[1] for v in base.values())/96
    print(f"baseline rerank N=6 skip: Hit={b_h:.3f} MRR={b_m:.3f}")
    nor=evaluate(lambda q:D[q]["fused"]); print(f"RRF only             : Hit={sum(v[0] for v in nor.values())/96:.3f} MRR={sum(v[1] for v in nor.values())/96:.3f}")
    rows=[]
    for N in (4,6,8,10,12):
        for w in (0.0,0.5,1.0,2.0,4.0):
            for skip in (True,False):
                r=evaluate(mk(N,w,skip)); h=sum(v[0] for v in r.values())/96; m=sum(v[1] for v in r.values())/96
                d,lo,hi=boot(r,base); rows.append((m,h,N,w,skip,d,lo,hi))
    rows.sort(reverse=True)
    for m,h,N,w,skip,d,lo,hi in rows[:10]: print(f"N={N:2d} w={w:3.1f} skip={skip!s:5s} Hit={h:.3f} MRR={m:.3f} dMRR_vs_base={d:+.3f} [{lo:+.3f},{hi:+.3f}]")
if __name__=="__main__": main()

def cv():
    import random
    qs=qs_all(); D=pickle.load(open("/home/user/exp/lab5.pkl","rb"))
    store=build(None,512,64,"s512"); chunks={c.chunk_id:c for c in store.all_chunks()}
    rel={q.id:{c:retrieval_metrics([chunks[c]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in D[q.id]["fused"]} for q in qs}
    def agree(d): return d["va"] and d["bb"] and d["va"][0]==d["bb"][0]
    def order(qid,N,w,skip):
        d=D[qid]; fused=d["fused"][:N]
        if skip and agree(d): return d["fused"]
        sc=d["scores"][:N]; mu=statistics.mean(sc); sd=statistics.pstdev(sc) or 1.0
        tot=[(sc[i]-mu)/sd - w*i/max(1,N-1) for i in range(len(fused))]
        o=sorted(range(len(fused)),key=lambda i:(-tot[i],i)); return [fused[i] for i in o]+d["fused"][N:]
    def mrr(ids,N,w,skip):
        t=0.0
        for qid in ids:
            for i,c in enumerate(order(qid,N,w,skip)[:5],1):
                if rel[qid].get(c): t+=1/i; break
        return t/len(ids)
    grid=[(N,w,s) for N in (4,6,8,10,12) for w in (0.0,0.5,1.0,2.0,4.0) for s in (True,False)]
    ids=[q.id for q in qs]; rng=random.Random(0); gains=[]; chosen=[]
    for _ in range(40):
        rng.shuffle(ids); a,b=ids[:48],ids[48:]
        for tr,te in ((a,b),(b,a)):
            best=max(grid,key=lambda g:mrr(tr,*g)); chosen.append(best)
            gains.append(mrr(te,*best)-mrr(te,6,0.0,True))
    gains.sort(); m=statistics.mean(gains)
    print(f"CV (choose on half, test on other half, 80 trials): mean test dMRR vs baseline = {m:+.3f}, 5th-95th pct [{gains[4]:+.3f}, {gains[75]:+.3f}], positive in {sum(g>0 for g in gains)}/80")
    from collections import Counter
    print("most chosen:",Counter(chosen).most_common(4))
if __name__=="__main__": cv()
