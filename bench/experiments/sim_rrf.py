import sys,pickle,itertools; sys.path.insert(0,"/home/user/exp")
from lab import qs_all,retrieval_metrics,build,boot
def main():
    qs=qs_all(); D=pickle.load(open("/home/user/exp/lab5.pkl","rb"))
    store=build(None,512,64,"s512"); chunks={c.chunk_id:c for c in store.all_chunks()}
    rel={}
    for q in qs:
        ids=set(D[q.id]["va"])|set(D[q.id]["bb"])
        rel[q.id]={c:retrieval_metrics([chunks[c]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in ids}
    def fuse(d,wv,wb,k):
        s={}
        for w,lst in ((wv,d["va"]),(wb,d["bb"])):
            for r,c in enumerate(lst,1): s[c]=s.get(c,0)+w/(k+r)
        return sorted(s,key=lambda c:(-s[c],c))
    def ev(wv,wb,k):
        res={};rec={5:0,10:0,20:0}
        for q in qs:
            o=fuse(D[q.id],wv,wb,k); hit=rr=0
            for i,c in enumerate(o[:5],1):
                if rel[q.id].get(c): hit=1;rr=1/i;break
            res[q.id]=(float(hit),rr)
            for n in rec: rec[n]+=any(rel[q.id].get(c) for c in o[:n])
        return res,{n:v/len(qs) for n,v in rec.items()}
    base,brec=ev(1,1,60)
    print(f"baseline RRF k=60 w=1/1: Hit5={sum(v[0] for v in base.values())/96:.3f} MRR5={sum(v[1] for v in base.values())/96:.3f} recall@5/10/20={brec[5]:.3f}/{brec[10]:.3f}/{brec[20]:.3f}")
    rows=[]
    for wv,wb,k in itertools.product((0.5,1,1.5,2,3),(0.5,1,1.5,2),(10,30,60,100)):
        r,rec=ev(wv,wb,k); m=sum(v[1] for v in r.values())/96; h=sum(v[0] for v in r.values())/96
        d,lo,hi=boot(r,base); rows.append((rec[10]+rec[20],m,h,wv,wb,k,rec,d,lo,hi))
    rows.sort(reverse=True)
    for _,m,h,wv,wb,k,rec,d,lo,hi in rows[:8]:
        print(f"wv={wv} wb={wb} k={k:3d}: Hit5={h:.3f} MRR5={m:.3f} recall@10/20={rec[10]:.3f}/{rec[20]:.3f} dMRR={d:+.3f} [{lo:+.3f},{hi:+.3f}]")
if __name__=="__main__": main()

def cv():
    import random,statistics
    qs=qs_all(); D=pickle.load(open("/home/user/exp/lab5.pkl","rb"))
    store=build(None,512,64,"s512"); chunks={c.chunk_id:c for c in store.all_chunks()}
    rel={q.id:{c:retrieval_metrics([chunks[c]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0 for c in set(D[q.id]["va"])|set(D[q.id]["bb"])} for q in qs}
    def mrr(ids,wv,wb,k):
        t=0.0
        for qid in ids:
            d=D[qid]; s={}
            for w,lst in ((wv,d["va"]),(wb,d["bb"])):
                for r,c in enumerate(lst,1): s[c]=s.get(c,0)+w/(k+r)
            for i,c in enumerate(sorted(s,key=lambda c:(-s[c],c))[:5],1):
                if rel[qid].get(c): t+=1/i;break
        return t/len(ids)
    grid=list(itertools.product((0.5,1,1.5,2,3),(0.5,1,1.5,2),(10,30,60,100)))
    ids=[q.id for q in qs]; rng=random.Random(1); gains=[]; picks=[]
    for _ in range(40):
        rng.shuffle(ids); a,b=ids[:48],ids[48:]
        for tr,te in ((a,b),(b,a)):
            best=max(grid,key=lambda g:mrr(tr,*g)); picks.append(best)
            gains.append(mrr(te,*best)-mrr(te,1,1,60))
    gains.sort()
    print(f"CV: mean test dMRR vs RRF 1/1/60 = {statistics.mean(gains):+.3f}, 5-95% [{gains[4]:+.3f},{gains[75]:+.3f}], positive {sum(g>0 for g in gains)}/80")
    from collections import Counter
    print("most chosen:",Counter(picks).most_common(5))
if __name__=="__main__": cv()
