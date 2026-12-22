import sys,re,unicodedata,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from lab12 import chunks_all
from restore import AccentRestorer
from docu.corpus import strip_accents
from docu.sparse import SparseBM25
from dataclasses import replace
def main():
    qo=qs_all(); para=paraphrases(); qpa=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    chunks=chunks_all(); R=AccentRestorer([c.text for c in chunks])
    ex=[q for q in qo[:3]]
    for q in ex: print("orig :",q.text,"\n  una :",strip_accents(q.text).lower(),"\n  rest:",R.restore(strip_accents(q.text).lower()))
    m=SentenceTransformer("AITeamVN/Vietnamese_Embedding",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    enc=lambda t,bs=4:(lambda v:v/np.linalg.norm(v,axis=1,keepdims=True))(m.encode(t,batch_size=bs,convert_to_tensor=True).float().numpy())
    norm=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t))
    D=enc([norm(c.text) for c in chunks]); bm=SparseBM25(); bm.add_block("x",chunks)
    rel=lambda q,c: retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
    def score(q,order):
        for i,c in enumerate(order[:5],1):
            if rel(q,chunks[c]): return 1.0,1/i
        return 0.0,0.0
    def accuracy(q):  # how many words restored exactly
        a=TOK_(norm(q.text).lower()); b=TOK_(R.restore(strip_accents(q.text).lower())); return sum(x==y for x,y in zip(a,b))/max(1,len(a))
    TOK_=lambda s:re.findall(r"\w+",s)
    for name,qs in (("orig",qo),("para",qpa)):
        acc=sum(accuracy(q) for q in qs)/len(qs)
        Qr=enc([R.restore(strip_accents(q.text).lower()) for q in qs],8); S=Q=Qr@D.T
        r=[score(q,list(np.argsort(-S[i])[:5])) for i,q in enumerate(qs)]
        print(f"{name}: word restoration accuracy {acc:.3f} | dense on RESTORED query: Hit5={sum(x[0] for x in r)/len(r):.3f} MRR5={sum(x[1] for x in r)/len(r):.3f}",flush=True)
if __name__=="__main__": main()
