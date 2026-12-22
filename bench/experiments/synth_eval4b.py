import sys,json,dataclasses,pickle; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from docsqa.retrieval import reciprocal_rank_fusion
from docu.synth import SyntheticQuestion,filter_lowest
import numpy as np
def main():
    qs=qs_all(); emb=Emb(False); store=build(emb,512,64,"s512"); ce=reranker()
    chunks={c.chunk_id:c for c in store.all_chunks()}
    syn=[SyntheticQuestion(**json.loads(l)) for l in open("/home/user/exp/synth_qwen4b.jsonl")]
    print("synthetic questions:",len(syn),"covering",len({s.chunk_id for s in syn}),"of",len(chunks),"chunks",flush=True)
    # doc2query--: drop lowest 30% by cross-encoder(question, source chunk)
    sc={id(s):float(x) for s,x in zip(syn,ce.predict([(s.question,chunks[s.chunk_id].text) for s in syn],batch_size=16))}
    syn_f=filter_lowest(syn,lambda s:sc[id(s)],0.3); print("after filter:",len(syn_f),flush=True)
    # round-trip filter: the question must retrieve its own chunk in the vector top-3
    v_rt=VectorRetriever(store,emb,top_k=3)
    syn_rt=[s for s in syn if s.chunk_id in {h.chunk.chunk_id for h in v_rt.retrieve(s.question)}]
    print("after round-trip filter:",len(syn_rt),flush=True)
    def bm_for(sq):
        extra={}
        for s in sq: extra.setdefault(s.chunk_id,[]).append(s.question)
        aug=[dataclasses.replace(c,text=c.text+"\n"+"\n".join(extra.get(c.chunk_id,[]))) for c in chunks.values()]
        return BM25Index.build(aug)
    def chan_for(sq):
        vec=np.array(emb.embed_documents([s.question for s in sq]),dtype=np.float32); return vec,[s.chunk_id for s in sq]
    v50=VectorRetriever(store,emb,top_k=50); bm0=BM25Index.from_store(store)
    variants={"base":(bm0,None),"bm25+exp":(bm_for(syn),None),"bank-channel":(bm0,chan_for(syn)),"exp+bank":(bm_for(syn),chan_for(syn)),"exp+bank (filtered)":(bm_for(syn_f),chan_for(syn_f)),"exp+bank (round-trip)":(bm_for(syn_rt),chan_for(syn_rt)),"bank (round-trip)":(bm0,chan_for(syn_rt))}
    def run(bm,chan,N):
        res={};lat=[]
        for q in qs:
            t0=time.perf_counter()
            va=[h.chunk.chunk_id for h in v50.retrieve(q.text)]; bb=[c for c,_ in bm.search_filtered(q.text,50,None)]
            lists=[va,bb]
            if chan:
                qv=np.array(emb.embed_query(q.text),dtype=np.float32); sims=chan[0]@qv; best={}
                for s,cid in zip(sims,chan[1]):
                    if cid not in best or s>best[cid]: best[cid]=float(s)
                lists.append([c for c,_ in sorted(best.items(),key=lambda x:-x[1])[:50]])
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
            if name!="base": d,lo,hi=boot(res,out[("base",N)]); print(f"     vs base same N: dMRR={d:+.3f} CI[{lo:+.3f},{hi:+.3f}]; dHit={boot(res,out[('base',N)],0)[0]:+.3f}",flush=True)
    pickle.dump(out,open("/home/user/exp/synth_eval4b.pkl","wb"))
if __name__=="__main__": main()
