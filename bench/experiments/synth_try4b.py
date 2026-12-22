import sys,pickle,time,json,collections; sys.path.insert(0,"/home/user/doc-understanding/src")
from docu.generation import OllamaGenerator
from docu.synth import generate_for_chunks
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
chunks=sorted({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values(),key=lambda c:c.chunk_id)
# the 1.7B model failed on many chunks: sample 8 spread across the corpus
pick=chunks[::28][:8]
g=OllamaGenerator("http://127.0.0.1:11434","qwen3:4b-instruct",num_ctx=4096,timeout=900,num_predict=420)
tot=0;kept=0;rej=collections.Counter()
for c in pick:
    t=time.time(); out,st=generate_for_chunks(g,[c],3,"qwen3:4b-instruct"); dt=time.time()-t; tot+=dt; kept+=st.kept; rej.update(st.rejected)
    print(f"{dt:.0f}s kept={st.kept} rej={dict(st.rejected)} unp={st.unparsable}",flush=True)
    for q in out[:2]: print("   Q:",q.question)
print(f"mean {tot/len(pick):.0f}s/chunk, kept {kept}/{3*len(pick)}, rejected {dict(rej)}")
