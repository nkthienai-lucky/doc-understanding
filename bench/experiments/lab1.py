import sys; sys.path.insert(0,"/home/user/exp")
from lab import *
def main():
    blocks(); qs=qs_all(); ce=reranker(); emb=Emb(False)
    out={}
    for size,ov in ((512,64),(256,32),(128,24)):
        store=build(emb,size,ov,f"s{size}"); c,t=coverage(qs,store); print(f"-- chunks size={size}: {len(store.all_chunks())} chunks, span coverage {c}/{t}",flush=True)
        for N in (0,6):
            res,lat=evaluate(store,emb,qs,ce,N); out[(size,N)]=res; summ(res,lat,f"size{size} N={N}")
    import pickle; pickle.dump(out,open("/home/user/exp/lab1.pkl","wb"))
    base=out[(512,0)]
    for k,v in out.items():
        if k!=(512,0): d,lo,hi=boot(v,base); print(f"vs size512 no-rerank: size{k[0]} N={k[1]} dMRR={d:+.3f} CI[{lo:+.3f},{hi:+.3f}]")
if __name__=="__main__": main()
