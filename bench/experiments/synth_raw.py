import sys,pickle; sys.path.insert(0,"/home/user/doc-understanding/src")
from docu.generation import OllamaGenerator
from docu.synth import build_messages
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
c=list({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values())[0]
g=OllamaGenerator("http://127.0.0.1:11434","qwen3:1.7b",num_ctx=4096,timeout=600,num_predict=500)
r=g.generate(build_messages(c.text,3)); print(len(r)); print(r[:900]); print("....",r[-300:])
