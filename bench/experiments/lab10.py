import sys,json,glob,re,unicodedata; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from dataclasses import replace
def norm(s): return re.sub(r"\s+"," ",unicodedata.normalize("NFC",s)).casefold()
def relevant(chunk_text,spans,probe=70):
    t=norm(chunk_text)
    for sp in spans:
        s=norm(sp)
        if s in t or s[:probe] in t or s[-probe:] in t: return True
    return False
def vec_eval(store,emb,qs):
    v=VectorRetriever(store,emb,top_k=50); res={}
    for q in qs:
        top=[h.chunk for h in v.retrieve(q.text)][:5]; hit=rr=0
        for i,c in enumerate(top,1):
            if relevant(c.text,q.gold_spans): hit=1;rr=1/i;break
        res[q.id]=(float(hit),rr)
    return res
def main():
    qo=qs_all(); para=paraphrases(); qp=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    emb=Emb(False)
    for size in (512,256,128):
        store=build(emb,size,{512:64,256:32,128:24}[size],f"s{size}")
        for name,qs in (("orig",qo),("para",qp)):
            r=vec_eval(store,emb,qs); print(f"vector-only chunk={size:3d} ({len(store.all_chunks())} chunks) {name}: Hit5={sum(v[0] for v in r.values())/len(r):.3f} MRR5={sum(v[1] for v in r.values())/len(r):.3f}",flush=True)
if __name__=="__main__": main()
