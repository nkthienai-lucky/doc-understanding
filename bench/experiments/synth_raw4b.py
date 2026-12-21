import sys,pickle; sys.path.insert(0,"/home/user/doc-understanding/src")
from docu.generation import OllamaGenerator
from docu.synth import build_messages
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
c=sorted({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values(),key=lambda c:c.chunk_id)[0]
g=OllamaGenerator("http://127.0.0.1:11434","qwen3:4b",num_ctx=4096,timeout=900,num_predict=420)
m=build_messages(c.text,3); m[1]['content']+='\n/no_think'
import time; t=time.time(); r=g.generate(m); print(round(time.time()-t),'s'); print(len(r)); print(repr(r[:500])); print("....",repr(r[-200:]))
