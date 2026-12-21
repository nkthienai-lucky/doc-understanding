import sys,pickle; sys.path.insert(0,"/home/user/exp")
from lab import *
sys.path.insert(0,'/home/user/doc-understanding/src')
from docu.bm25 import reciprocal_rank_fusion
def main():
    qs=qs_all(); emb=Emb(False); store=build(emb,512,64,"s512"); ce=reranker()
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    chunks={c.chunk_id:c for c in store.all_chunks()}
    data={}
    for q in qs:
        va=[h.chunk.chunk_id for h in v50.retrieve(q.text)]; bb=[c for c,_ in bm.search_filtered(q.text,50,None)]
        fused=[c for c,_ in reciprocal_rank_fusion([va,bb],k=10,weights=[1.0,2.0])][:12]
        sc=[float(x) for x in ce.predict([(q.text,chunks[c].text) for c in fused],batch_size=16)]
        data[q.id]=dict(va=va,bb=bb,fused=fused,scores=sc)
    pickle.dump(data,open("/home/user/exp/lab7.pkl","wb")); print("saved",len(data))
if __name__=="__main__": main()
