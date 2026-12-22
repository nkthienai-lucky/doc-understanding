import sys,pickle,json,time,os; sys.path.insert(0,"/home/user/doc-understanding/src")
from dataclasses import asdict
from docu.generation import OllamaGenerator
from docu.synth import generate_for_chunks
OUT="/home/user/exp/synth_qwen4b.jsonl"
D=pickle.load(open("/home/user/exp/cache.pkl","rb"))
chunks=sorted({c.chunk_id:c for cs in D["cands"].values() for c in cs}.values(),key=lambda c:c.chunk_id)
done={json.loads(l)["chunk_id"] for l in open(OUT)} if os.path.exists(OUT) else set()
done_chunks=set(json.load(open(OUT+".done"))) if os.path.exists(OUT+".done") else set()
g=OllamaGenerator("http://127.0.0.1:11434","qwen3:4b-instruct",num_ctx=4096,timeout=900,num_predict=420)
t0=time.time()
for i,c in enumerate(chunks):
    if c.chunk_id in done_chunks: continue
    out,st=generate_for_chunks(g,[c],3,"qwen3:4b-instruct")
    with open(OUT,"a") as f:
        for q in out: f.write(json.dumps(asdict(q),ensure_ascii=False)+"\n")
    done_chunks.add(c.chunk_id); json.dump(sorted(done_chunks),open(OUT+".done","w"))
    print(f"{len(done_chunks)}/{len(chunks)} kept={st.kept} rej={dict(st.rejected)} fail={st.generation_failures} unp={st.unparsable} elapsed={time.time()-t0:.0f}s",flush=True)
print("DONE")
