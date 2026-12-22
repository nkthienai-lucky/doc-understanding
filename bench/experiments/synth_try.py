import sys,pickle,time,json; sys.path.insert(0,"/home/user/doc-understanding/src"); sys.path.insert(0,"/home/user/exp")
from docu.generation import OllamaGenerator
from docu.synth import generate_for_chunks
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
chunks=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())
print(len(chunks),"unique chunks in cache")
g=OllamaGenerator("http://127.0.0.1:11434","qwen3:1.7b",num_ctx=4096,timeout=600,num_predict=500)
for c in chunks[:2]:
    t=time.time(); out,st=generate_for_chunks(g,[c],3,"qwen3:1.7b"); print(round(time.time()-t,1),"s",st.kept,"kept",dict(st.rejected),"fail",st.generation_failures,"unparsable",st.unparsable)
    for q in out: print("  Q:",q.question,"| A:",q.answer[:60])
