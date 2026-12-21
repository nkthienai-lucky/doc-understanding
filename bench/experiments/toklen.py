import sys,pickle; sys.path.insert(0,"/home/user/exp")
from lab import *
from transformers import AutoTokenizer
def main():
    tk=AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-0.6B")
    ch=[c for _,_,bl in blocks() for c in chunk_blocks(bl,doc_id="x",size=512,overlap=64,count_tokens=lambda t:len(t.split()))]
    a=[len(tk(unicodedata.normalize("NFC",re.sub(r"\s+"," ",c.text))).input_ids) for c in ch]
    s=[len(tk(canonical_text(c.text)).input_ids) for c in ch]
    import statistics as st
    for n,v in (("accents",a),("stripped",s)): print(n,"median",st.median(v),"max",max(v),"> 1024:",sum(x>1024 for x in v),"of",len(v))
if __name__=="__main__": main()
