import sys,re,unicodedata,math; sys.path.insert(0,"/home/user/doc-understanding/src")
from collections import Counter,defaultdict
from docu.corpus import strip_accents
TOK=re.compile(r"\w+",re.UNICODE)
class AccentRestorer:
    """Restore Vietnamese diacritics from corpus statistics (unigram + bigram Viterbi)."""
    def __init__(self,texts):
        self.uni=Counter(); self.bi=Counter(); self.forms=defaultdict(Counter)
        for t in texts:
            w=[x.lower() for x in TOK.findall(unicodedata.normalize("NFC",t))]
            self.uni.update(w); self.bi.update(zip(w,w[1:]))
            for x in set(w): self.forms[strip_accents(x)][x]+=0
        for x,c in self.uni.items(): self.forms[strip_accents(x)][x]=c
        self.total=sum(self.uni.values())
    def restore(self,query):
        raw=TOK.findall(unicodedata.normalize("NFC",query))
        cands=[]
        for r in raw:
            low=r.lower(); key=strip_accents(low)
            opts=[f for f,_ in self.forms.get(key,{}).items()] or [low]
            # a token that already carries diacritics is trusted as typed
            if low!=key: opts=[low]
            cands.append(opts)
        # Viterbi with bigram counts, add-one smoothed against unigram
        prev=[(math.log((self.uni[o]+1)/(self.total+1)),[o]) for o in cands[0]] if cands else []
        for opts in cands[1:]:
            cur=[]
            for o in opts:
                best=max(((s+math.log((self.bi[(p[-1],o)]+0.1)/(self.uni[p[-1]]+1))+0.3*math.log((self.uni[o]+1)/(self.total+1)),p) for s,p in prev),key=lambda x:x[0])
                cur.append((best[0],best[1]+[o]))
            prev=cur
        return " ".join(max(prev,key=lambda x:x[0])[1]) if prev else query
