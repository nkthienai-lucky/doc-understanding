import sys,json,dataclasses,pickle; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from docsqa.retrieval import reciprocal_rank_fusion
from docu.synth import SyntheticQuestion,filter_per_chunk
import numpy as np
def main():
    qs=qs_all(); emb=Emb(False); store=build(emb,512,64,"s512"); ce=reranker()
    cl=store.all_chunks(); chunks={c.chunk_id:c for c in cl}; idx={c.chunk_id:i for i,c in enumerate(cl)}; ids=[c.chunk_id for c in cl]
    syn=[SyntheticQuestion(**json.loads(l)) for l in open("/home/user/exp/synth_qwen4b.jsonl")]
    _orig=emb.embed_query; _last={}
    def _memo(t):
        k=canonical_text(t)
        if _last.get('t')!=k: _last['t']=k; _last['v']=_orig(t)
        return _last['v']
    v50=VectorRetriever(store,emb,top_k=50)
    emb.embed_query=_memo
    # round-trip rank of the source chunk when the question itself is the query (lower = better; 51 = not found)
    rt={}
    for s in syn:
        r=[h.chunk.chunk_id for h in v50.retrieve(s.question)]
        rt[id(s)]=float(r.index(s.chunk_id)+1 if s.chunk_id in r else 51)
    print("questions",len(syn),"| round-trip rank 1:",sum(v==1 for v in rt.values()),"top3:",sum(v<=3 for v in rt.values()),"not found:",sum(v==51 for v in rt.values()),flush=True)
    sets={"all":syn}
    def bm_for(sq):
        extra={}
        for s in sq: extra.setdefault(s.chunk_id,[]).append(s.question)
        return BM25Index.build([dataclasses.replace(c,text=c.text+"\n"+"\n".join(extra.get(c.chunk_id,[]))) for c in cl])
    def chan_for(sq):
        return np.array(emb.embed_documents([s.question for s in sq]),dtype=np.float32),np.array([idx[s.chunk_id] for s in sq])
    bm0=BM25Index.from_store(store)
    variants={"base":(bm0,None)}
    for name,sq in sets.items():
        variants[f"bank [{name}] ({len(sq)}q)"]=(bm0,chan_for(sq))
    def run(bm,chan,N):
        res={};lat=[]
        for q in qs:
            t0=time.perf_counter()
            va=[h.chunk.chunk_id for h in v50.retrieve(q.text)]; bb=[c for c,_ in bm.search_filtered(q.text,50,None)]
            lists=[va,bb]
            if chan:
                qv=np.array(emb.embed_query(q.text),dtype=np.float32); sims=chan[0]@qv
                best=np.full(len(ids),-9.0,dtype=np.float32); np.maximum.at(best,chan[1],sims)
                order=np.argsort(-best)[:50]; lists.append([ids[i] for i in order if best[i]>-9.0])
            fused=[cid for cid,_ in reciprocal_rank_fusion(lists,k=DOCS_QA_RRF_K)]
            c=[chunks[i] for i in fused[:(N or 5)]]
            if N: s_=ce.predict([(q.text,x.text) for x in c],batch_size=16); o=sorted(range(len(c)),key=lambda i:(-float(s_[i]),i)); c=[c[i] for i in o]
            lat.append((time.perf_counter()-t0)*1000)
            s2=retrieval_metrics(c[:5],q.gold_pages,q.gold_spans,5); res[q.id]=(float(s2.reciprocal_rank>0),s2.reciprocal_rank)
        return res,lat
    out={}
    for N in (0,6):
        for name,(bm,chan) in variants.items():
            res,lat=run(bm,chan,N); out[(name,N)]=res; summ(res,lat,f"{name} N={N}")
            if name!="base": d,lo,hi=boot(res,out[("base",N)]); print(f"     vs base: dMRR={d:+.3f} CI[{lo:+.3f},{hi:+.3f}]; dHit={boot(res,out[('base',N)],0)[0]:+.3f}",flush=True)
    pickle.dump(out,open("/home/user/exp/synth_eval5b.pkl","wb"))
if __name__=="__main__": main()
