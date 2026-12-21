import sys,pickle,itertools,statistics,random; sys.path.insert(0,"/home/user/exp")
from lab import boot
D=pickle.load(open("/home/user/exp/lab13.pkl","rb")); IDS=list(D)
def fuse(d,wv,wb,k):
    s={}
    for w,lst in ((wv,d["va"]),(wb,d["bb"])):
        for r,c in enumerate(lst,1): s[c]=s.get(c,0)+w/(k+r)
    return sorted(s,key=lambda c:(-s[c],c))
def order(qid,wv,wb,k,N,w,skip):
    d=D[qid]; f=fuse(d,wv,wb,k)
    if N==0 or (skip and d["va"] and d["bb"] and d["va"][0]==d["bb"][0]): return f
    cand=f[:N]; sc=[d["scores"].get(c) for c in cand]
    if any(x is None for x in sc): return f   # not cached (outside the top-12 union)
    mu=statistics.mean(sc); sd=statistics.pstdev(sc) or 1.0
    tot=[(sc[i]-mu)/sd - w*i/max(1,N-1) for i in range(N)]
    o=sorted(range(N),key=lambda i:(-tot[i],i)); return [cand[i] for i in o]+f[N:]
def rr(qid,o):
    for i,c in enumerate(o[:5],1):
        if D[qid]["rel"].get(c): return 1.0,1/i
    return 0.0,0.0
def ev(cfg,ids):
    return {q:rr(q,order(q,*cfg)) for q in ids}
def mean(r,i): return sum(v[i] for v in r.values())/len(r)
SETS={s:[q for q in IDS if D[q]["set"]==s] for s in ("orig","para")}
def report(name,cfg):
    out=[]
    for s,ids in SETS.items():
        r=ev(cfg,ids); out.append(f"{s}: Hit={mean(r,0):.3f} MRR={mean(r,1):.3f}")
    print(f"{name:42s} "+" | ".join(out),flush=True)
print("== single signals / baselines")
report("vector only (wv=1,wb=0)",(1,0,60,0,0,False))
report("bm25 only (wv=0,wb=1)",(0,1,60,0,0,False))
report("RRF 1:1 k60",(1,1,60,0,0,False))
report("RRF 1:2 k10 (previous default)",(1,2,10,0,0,False))
report("RRF 2:1 k10",(2,1,10,0,0,False))
report("RRF 3:1 k10",(3,1,10,0,0,False))
report("RRF 2:1 k60",(2,1,60,0,0,False))
print("== grid on the COMBINED 192 questions (top by mean MRR)")
grid=[(wv,wb,k,N,w,s) for wv in (1,2,3) for wb in (0.5,1) for k in (10,30,60) for N in (0,4,6,8) for w in ((0,) if N==0 else (0,1,2,4)) for s in ((False,) if N==0 else (True,False))]
rows=[]
for g in grid:
    r=ev(g,IDS); rows.append((mean(r,1),mean(r,0),g))
rows.sort(reverse=True)
for m,h,g in rows[:8]:
    print(f"wv={g[0]} wb={g[1]} k={g[2]:2d} N={g[3]} w={g[4]} skip={g[5]!s:5s} combined Hit={h:.3f} MRR={m:.3f}",flush=True)
best=rows[0][2]; report("BEST on combined",best)
base_cfg=(1,0.5,60,0,0,False)
rb=ev(base_cfg,IDS); rbest=ev(best,IDS); d,lo,hi=boot(rbest,rb); print(f"best vs vector-ish RRF 1:0.5: dMRR {d:+.3f} [{lo:+.3f},{hi:+.3f}]")
rv=ev((1,0,60,0,0,False),IDS); d,lo,hi=boot(rbest,rv); print(f"best vs vector only: dMRR {d:+.3f} [{lo:+.3f},{hi:+.3f}]")
print("== cross-validation on combined (choose on half, test on other half; 60 trials)")
rng=random.Random(2); gains=[]; picks=[]
grid=grid+[(1,0,60,0,0,False)]
pre={g:ev(g,IDS) for g in grid}
for _ in range(30):
    ids=IDS[:]; rng.shuffle(ids); a,b=ids[:96],ids[96:]
    for tr,te in ((a,b),(b,a)):
        bestg=max(grid,key=lambda g:sum(pre[g][q][1] for q in tr)); picks.append(bestg)
        gains.append(sum(pre[bestg][q][1] for q in te)/len(te)-sum(pre[(1,0,60,0,0,False)][q][1] for q in te)/len(te))
gains.sort(); print(f"CV test dMRR vs vector-only: mean {statistics.mean(gains):+.3f} [{gains[3]:+.3f},{gains[-4]:+.3f}] positive {sum(g>0 for g in gains)}/{len(gains)}")
from collections import Counter; print("most chosen:",Counter(picks).most_common(4))

print("== is the reranker worth it, given the new fusion? (same fusion with and without)")
F=(2,0.5,10)
for N,w,skip in ((0,0,False),(4,2,True),(4,4,True),(6,4,True),(6,4,False),(8,4,True)):
    cfg=F+(N,w,skip); r=ev(cfg,IDS); b=ev(F+(0,0,False),IDS); d,lo,hi=boot(r,b)
    parts=[f"{s}: {mean(ev(cfg,ids),0):.3f}/{mean(ev(cfg,ids),1):.3f}" for s,ids in SETS.items()]
    print(f"fusion 2:0.5 k10 N={N} w={w} skip={skip!s:5s} combined MRR={mean(r,1):.3f} dMRR vs no-rerank {d:+.3f} [{lo:+.3f},{hi:+.3f}] | "+" | ".join(parts))
