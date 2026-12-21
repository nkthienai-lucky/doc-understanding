import sys,torch
sys.path.insert(0,"/home/user/exp")
from variants import *
if __name__=="__main__":
    for name in sys.argv[1:]:
        try:
            m=CrossEncoder(name,device="cpu",max_length=512); m.model.to(torch.bfloat16)
            m.predict([("a","b")]*4,batch_size=4)
        except Exception as e:
            print(name,"LOAD FAIL",type(e).__name__,str(e)[:120],flush=True); continue
        n=sum(p.numel() for p in m.model.parameters())/1e6; print(f"== {name} ({n:.0f}M params)",flush=True)
        for N in (10,20): run(m,N,label=name.split('/')[-1][:30])
