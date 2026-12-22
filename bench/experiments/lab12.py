import sys,json,re,unicodedata,time,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from dataclasses import replace
from docu.corpus import strip_accents
def chunks_all():
    out=[]
    for did,name,bl in blocks():
        out+=chunk_blocks(bl,doc_id=did,size=512,overlap=64,count_tokens=lambda t:len(t.split()))
    return out
def prep(t,strip): 
    t=re.sub(r"\s+"," ",unicodedata.normalize("NFC",t)); return strip_accents(t) if strip else t
def main():
    spec=json.loads(sys.argv[1]); qo=qs_all(); para=paraphrases(); qp=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    chunks=chunks_all(); print("chunks",len(chunks),flush=True)
    t0=time.time(); m=SentenceTransformer(spec["name"],device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=spec.get("max_len",1024)
    def enc(texts,bs=4):
        v=m.encode(texts,batch_size=bs,convert_to_tensor=True).float().numpy(); return v/np.linalg.norm(v,axis=1,keepdims=True)
    for strip in spec.get("strips",[False,True]):
        D=enc([spec.get("dp","")+prep(c.text,strip) for c in chunks]); el=time.time()-t0
        for lab,qs in (("orig",qo),("para",qp)):
            Q=enc([spec.get("qp","")+prep(q.text,strip) for q in qs],bs=8); S=Q@D.T
            hit=mrr=0
            for qi,q in enumerate(qs):
                order=np.argsort(-S[qi])[:5]
                for rank,ci in enumerate(order,1):
                    if retrieval_metrics([chunks[ci]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0: hit+=1;mrr+=1/rank;break
            print(f"{spec['name'][:34]:34s} strip={strip!s:5s} {lab}: Hit5={hit/len(qs):.3f} MRR5={mrr/len(qs):.3f} ({el:.0f}s)",flush=True)
if __name__=="__main__": main()
