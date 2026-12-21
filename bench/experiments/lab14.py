import sys,json,glob,re,unicodedata,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from lab12 import chunks_all
from docu.sparse import SparseBM25
from docu.corpus import strip_accents
from dataclasses import replace
def main():
    qo=qs_all(); para=paraphrases()
    qpara=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    sets={"orig":qo,"para":qpara}
    chunks=chunks_all(); bm=SparseBM25(); bm.add_block("x",chunks)
    rel=lambda q,c: retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
    def score(q,order):
        for i,c in enumerate(order[:5],1):
            if rel(q,chunks[c]): return 1.0,1/i
        return 0.0,0.0
    print("== BM25 only")
    for name,qs in sets.items():
        for acc in ("accented","unaccented"):
            r=[score(q,[row for row,_ in bm.search(q.text if acc=="accented" else strip_accents(q.text).lower(),50)]) for q in qs]
            print(f"  BM25 {name} {acc}: Hit5={sum(x[0] for x in r)/len(r):.3f} MRR5={sum(x[1] for x in r)/len(r):.3f}",flush=True)
    m=SentenceTransformer("AITeamVN/Vietnamese_Embedding",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    enc=lambda t,bs=4:(lambda v:v/np.linalg.norm(v,axis=1,keepdims=True))(m.encode(t,batch_size=bs,convert_to_tensor=True).float().numpy())
    norm=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t))
    Dacc=enc([norm(c.text) for c in chunks]); Dstr=enc([strip_accents(norm(c.text)) for c in chunks])
    print("== dense (Vietnamese_Embedding)")
    for name,qs in sets.items():
        Qacc=enc([norm(q.text) for q in qs],8); Qstr=enc([strip_accents(norm(q.text)) for q in qs],8)
        for label,Q,D in (("accented q vs accented docs",Qacc,Dacc),("UNACCENTED q vs accented docs",Qstr,Dacc),("UNACCENTED q vs UNACCENTED docs",Qstr,Dstr)):
            S=Q@D.T; r=[score(q,list(np.argsort(-S[i])[:5])) for i,q in enumerate(qs)]
            print(f"  dense {name} {label}: Hit5={sum(x[0] for x in r)/len(r):.3f} MRR5={sum(x[1] for x in r)/len(r):.3f}",flush=True)
if __name__=="__main__": main()
