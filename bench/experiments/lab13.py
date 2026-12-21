import sys,json,pickle,re,unicodedata,numpy as np,torch; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import *
from lab9 import paraphrases
from dataclasses import replace
from docu.sparse import SparseBM25
from lab12 import chunks_all
NAME="AITeamVN/Vietnamese_Embedding"
def main():
    qo=qs_all(); para=paraphrases(); qp=[replace(q,id=q.id+"#p",text=para[q.id]) for q in qo if q.id in para]
    allq=[("orig",q) for q in qo]+[("para",q) for q in qp]
    chunks=chunks_all(); cid=[c.chunk_id for c in chunks]
    m=SentenceTransformer(NAME,device="cpu",model_kwargs={"torch_dtype":torch.bfloat16}); m.max_seq_length=1024
    enc=lambda t,bs=4:(lambda v:v/np.linalg.norm(v,axis=1,keepdims=True))(m.encode(t,batch_size=bs,convert_to_tensor=True).float().numpy())
    norm=lambda t:re.sub(r"\s+"," ",unicodedata.normalize("NFC",t))
    D=enc([norm(c.text) for c in chunks]); Q=enc([norm(q.text) for _,q in allq],8); S=Q@D.T
    bm=SparseBM25(); bm.add_block("x",chunks)
    ce=reranker()
    rel={};  # (qid,chunk idx)->bool
    data={}
    for qi,(setname,q) in enumerate(allq):
        va=[int(i) for i in np.argsort(-S[qi])[:50]]
        bb=[r for r,_ in bm.search(q.text,50)]
        data[q.id]=dict(set=setname,va=va,bb=bb,rel={},scores={})
        need=set(va[:12])|set(bb[:12])
        for r in list(va[:20])+list(bb[:20]): need.add(r)
        for r in need: data[q.id]["rel"][r]=retrieval_metrics([chunks[r]],q.gold_pages,q.gold_spans,1).reciprocal_rank>0
        order=sorted(need)
        sc=ce.predict([(q.text,chunks[r].text) for r in order],batch_size=16)
        data[q.id]["scores"]={r:float(s) for r,s in zip(order,sc)}
    pickle.dump(data,open("/home/user/exp/lab13.pkl","wb")); print("saved",len(data),flush=True)
if __name__=="__main__": main()
