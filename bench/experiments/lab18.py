import sys,time,numpy as np; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from lab12 import chunks_all
from docu.sparse import SparseBM25
from dataclasses import replace
def main():
    qo=qs_all(); para=paraphrases(); qpa=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    chunks=chunks_all(); bm=SparseBM25(); bm.add_block("x",chunks)
    rel=lambda q,c: retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
    for ratio in (None,0.5,0.3,0.2,0.1,0.05):
        out=[]
        for name,qs in (("orig",qo),("para",qpa)):
            h=m=0
            for q in qs:
                for rank,(r,_) in enumerate(bm.search(q.text,5,None,ratio),1):
                    if rel(q,chunks[r]): h+=1;m+=1/rank;break
            out.append(f"{name} Hit5={h/len(qs):.3f} MRR5={m/len(qs):.3f}")
        print(f"max_df_ratio={ratio!s:5s} BM25-only on the 223-chunk corpus: "+" | ".join(out),flush=True)
if __name__=="__main__": main()
