import sys,torch
sys.path.insert(0,"/home/user/exp")
from variants import *
NAME="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
if __name__=="__main__":
    for L in (512,384):
        for mode in ("bf16","int8"):
            m=CrossEncoder(NAME,device="cpu",max_length=L)
            if mode=="bf16": m.model.to(torch.bfloat16)
            else: torch.ao.quantization.quantize_dynamic(m.model,{torch.nn.Linear},dtype=torch.qint8,inplace=True)
            m.predict([("a","b")]*4,batch_size=4)
            for N in ((6,8,10,12) if mode=="bf16" else (10,20)): run(m,N,label=f"mMiniLM {mode} len{L}")
