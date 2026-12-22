import sys,threading,time,statistics; sys.path.insert(0,"/home/user/exp")
from lab import *
def main():
    qs=qs_all(); emb=Emb(False); store=build(emb,512,64,"s512"); ce=reranker()
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    def one(text,N=6):
        hits=hy.retrieve(text); c=[h.chunk for h in hits[:N]]
        sc=ce.predict([(text,x.text) for x in c],batch_size=16); return c
    for q in qs[:4]: one(q.text)
    for conc,thr in ((1,4),(2,2),(4,1)):
        torch.set_num_threads(thr); lat=[]; lock=threading.Lock(); idx=[0]; dur=45; t_end=time.time()+dur
        def worker():
            while time.time()<t_end:
                with lock: i=idx[0]; idx[0]+=1
                q=qs[i%len(qs)]; t=time.perf_counter(); one(q.text); l=(time.perf_counter()-t)*1000
                with lock: lat.append(l)
        if conc==1: worker()
        else:
            ts=[threading.Thread(target=worker) for _ in range(conc)]; [t.start() for t in ts]; [t.join() for t in ts]
        p=lambda v,x:sorted(v)[int(round(x*(len(v)-1)))]
        print(f"closed-loop conc={conc} torch_threads={thr}: {len(lat)/dur:.1f} QPS | latency p50={statistics.median(lat):.0f} p95={p(lat,.95):.0f} ms",flush=True)
if __name__=="__main__": main()
