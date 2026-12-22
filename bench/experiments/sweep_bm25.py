import sys,itertools; sys.path.insert(0,"/home/user/exp"); sys.path.insert(0,"/home/user/doc-understanding/src")
from lab import qs_all,retrieval_metrics,build
from docu.sparse import SparseBM25
def main():
    qs=qs_all(); store=build(None,512,64,"s512"); chunks=store.all_chunks()
    def run(k1,b):
        idx=SparseBM25(k1=k1,b=b); idx.add_block("x",chunks)
        h=m=0
        for q in qs:
            top=[chunks[r] for r,_ in idx.search(q.text,5)]
            rr=0
            for i,c in enumerate(top,1):
                if retrieval_metrics([c],q.gold_pages,q.gold_spans,1).reciprocal_rank>0: rr=1/i;break
            h+=rr>0;m+=rr
        return h/len(qs),m/len(qs)
    rows=[(run(k1,b)[1],run(k1,b)[0],k1,b) for k1,b in itertools.product((0.6,0.9,1.2,1.5,2.0,3.0),(0.3,0.5,0.75,0.9,1.0))]
    rows.sort(reverse=True)
    print("default k1=1.5 b=0.75 :",run(1.5,0.75))
    for m,h,k1,b in rows[:6]: print(f"k1={k1} b={b}: BM25-only Hit5={h:.3f} MRR5={m:.3f}")
if __name__=="__main__": main()
