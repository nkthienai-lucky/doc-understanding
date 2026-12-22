import sys,re,unicodedata,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from lab12 import chunks_all
from docu.accents import AccentRestorer
from docu.corpus import strip_accents
from dataclasses import replace
def main():
    qo=qs_all(); para=paraphrases(); qpa=[replace(q,text=para[q.id]) for q in qo if q.id in para]
    chunks=chunks_all(); words=[w.strip() for w in open("/tmp/claude-0/s/862432876437/scratchpad/viet74k.txt",encoding="utf-8") if w.strip()]
    variants={}
    r=AccentRestorer(); r.add_texts(c.text for c in chunks); variants["corpus only"]=r
    r=AccentRestorer(); r.add_lexicon(words); r.add_texts(c.text for c in chunks); variants["corpus + Viet74K lexicon"]=r
    r=AccentRestorer(); r.add_lexicon(words); variants["Viet74K lexicon only (no corpus)"]=r
    m=SentenceTransformer("AITeamVN/Vietnamese_Embedding",device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    enc=lambda t,bs=4:(lambda v:v/np.linalg.norm(v,axis=1,keepdims=True))(m.encode(t,batch_size=bs,convert_to_tensor=True).float().numpy())
    norm=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t)); D=enc([norm(c.text) for c in chunks])
    TOK=lambda s:re.findall(r"\w+",s)
    rel=lambda q,c: retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
    for vname,R in variants.items():
        for name,qs in (("orig",qo),("para",qpa)):
            U=[strip_accents(q.text).lower() for q in qs]; rest=[R.restore(u) for u in U]
            acc=sum(sum(x==y for x,y in zip(TOK(norm(q.text).lower()),TOK(rs)))/max(1,len(TOK(q.text))) for q,rs in zip(qs,rest))/len(qs)
            S=enc(rest,8)@D.T; h=mm=0
            for i,q in enumerate(qs):
                for rank,c in enumerate(np.argsort(-S[i])[:5],1):
                    if rel(q,chunks[c]): h+=1;mm+=1/rank;break
            print(f"{vname:34s} {name}: word accuracy {acc:.3f} | dense Hit5={h/len(qs):.3f} MRR5={mm/len(qs):.3f}",flush=True)
if __name__=="__main__": main()
