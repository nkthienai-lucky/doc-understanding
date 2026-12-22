import sys,torch,time,statistics
sys.path.insert(0,"/home/user/exp")
import variants
from variants import *
NAME="cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
if __name__=="__main__":
    m=CrossEncoder(NAME,device="cpu",max_length=512); m.model.to(torch.bfloat16)
    m.predict([("a","b")]*8,batch_size=8)
    for N in (6,8,10):
        for bs in (4,8,16):
            orig=m.predict
            m.predict=lambda pairs,batch_size=16,_o=orig,_b=bs:_o(pairs,batch_size=_b)
            run(m,N,label=f"mMiniLM bf16 len512 bs{bs}")
            m.predict=orig
