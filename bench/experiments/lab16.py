import sys,re,unicodedata,itertools,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from lab12 import chunks_all
from restore import AccentRestorer
from docu.corpus import strip_accents
from docu.sparse import SparseBM25
from docu.bm25 import reciprocal_rank_fusion
from dataclasses import replace
def main():
    qo=qs_all(); para=paraphrases(); qpa=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    chunks=chunks_all(); R=AccentRestorer([c.text for c in chunks]); bm=SparseBM25(); bm.add_block("x",chunks)
    m=SentenceTransformer("AITeamVN/Vietnamese_Embedding",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    enc=lambda t,bs=4:(lambda v:v/np.linalg.norm(v,axis=1,keepdims=True))(m.encode(t,batch_size=bs,convert_to_tensor=True).float().numpy())
    norm=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t)); D=enc([norm(c.text) for c in chunks])
    rel=lambda q,c: retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
    data={}
    for name,qs in (("orig",qo),("para",qpa)):
        U=[strip_accents(q.text).lower() for q in qs]
        va=[list(np.argsort(-(enc([R.restore(u)],1)@D.T)[0])[:50]) for u in U]
        bb=[[r for r,_ in bm.search(u,50)] for u in U]
        data[name]=(qs,va,bb)
    def ev(name,wv,wb,k):
        qs,va,bb=data[name]; h=mm=0
        for q,v,b in zip(qs,va,bb):
            f=[c for c,_ in reciprocal_rank_fusion([[int(x) for x in v],b],k=k,weights=[wv,wb])]
            for i,c in enumerate(f[:5],1):
                if rel(q,chunks[c]): h+=1;mm+=1/i;break
        return h/len(qs),mm/len(qs)
    print("unaccented queries, dense on RESTORED query + BM25 on raw unaccented query")
    print(" dense only      ",{n:tuple(round(x,3) for x in ev(n,1,0,60)) for n in data})
    print(" bm25 only       ",{n:tuple(round(x,3) for x in ev(n,0,1,60)) for n in data})
    rows=[]
    for wv,wb,k in itertools.product((0.5,1,2,3),(0.5,1,2),(10,30,60)):
        o=ev("orig",wv,wb,k); p=ev("para",wv,wb,k); rows.append(((o[1]+p[1])/2,wv,wb,k,o,p))
    rows.sort(reverse=True)
    for s,wv,wb,k,o,p in rows[:6]: print(f" wv={wv} wb={wb} k={k:2d}: orig Hit={o[0]:.3f} MRR={o[1]:.3f} | para Hit={p[0]:.3f} MRR={p[1]:.3f} | mean MRR={s:.3f}")
    for cfg in ((2,0.5,10),(1,1,60)): print(f" reference wv={cfg[0]} wb={cfg[1]} k={cfg[2]}:",ev('orig',*cfg),ev('para',*cfg))
if __name__=="__main__": main()
