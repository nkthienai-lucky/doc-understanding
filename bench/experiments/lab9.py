import sys,json,glob,pickle; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from dataclasses import replace
def paraphrases():
    para={}
    for f in sorted(glob.glob("/tmp/claude-0/s/862432876437/scratchpad/para/out_*.jsonl")):
        for l in open(f):
            if l.strip(): r=json.loads(l); para[r["id"]]=r["text"]
    return para
def vec_eval(store,emb,qs):
    v=VectorRetriever(store,emb,top_k=50); res={}
    for q in qs:
        top=[h.chunk for h in v.retrieve(q.text)][:5]; s=retrieval_metrics(top,q.gold_pages,q.gold_spans,5)
        res[q.id]=(float(s.reciprocal_rank>0),s.reciprocal_rank)
    return res
def main():
    qo=qs_all(); para=paraphrases(); qp=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    for label,accents,key in (("stripped",False,"s512"),("accented",True,"s512acc")):
        emb=Emb(accents); store=build(emb,512,64,key)
        for name,qs in (("orig",qo),("para",qp)):
            r=vec_eval(store,emb,qs); print(f"vector-only  {label:9s} {name}: Hit5={sum(v[0] for v in r.values())/len(r):.3f} MRR5={sum(v[1] for v in r.values())/len(r):.3f}",flush=True)
if __name__=="__main__": main()
