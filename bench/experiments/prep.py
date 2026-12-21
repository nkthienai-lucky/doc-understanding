"""Stage 1+2: ingest once, cache chunks/vectors and per-question RRF top-50 candidates."""
import sys,json,pickle,time
from pathlib import Path
sys.path.insert(0,"/home/user/doc-understanding")
from bench.docs_qa_baseline import InMemoryStore,DOCS_QA_CHUNK_SIZE,DOCS_QA_CHUNK_OVERLAP,DOCS_QA_RRF_K
from docsqa.bm25 import BM25Index
from docsqa.chunking import chunk_blocks
from docsqa.corpus import doc_id_from_bytes
from docsqa.embedding import OllamaEmbedder
from docsqa.eval.dataset import load_questions
from docsqa.parse import parse_pdf
from docsqa.retrieval import HybridRetriever,VectorRetriever,canonical_text
from docsqa.store import Hit
C=Path("/home/user/exp/cache.pkl")
def main():
    emb=OllamaEmbedder(host="http://127.0.0.1:11434",model="qwen3-embedding:0.6b",query_instruction="Given a web search query, retrieve relevant passages",timeout=900)
    store=InMemoryStore(lambda c,s:Hit(chunk=c,score=s))
    for pdf in sorted(Path("/home/user/corpus-m1").glob("*.pdf")):
        data=pdf.read_bytes(); did=doc_id_from_bytes(data)
        b=parse_pdf(pdf,max_pages=1000,timeout_s=3600)
        ch=chunk_blocks(b,doc_id=did,size=DOCS_QA_CHUNK_SIZE,overlap=DOCS_QA_CHUNK_OVERLAP,count_tokens=lambda t:len(t.split()))
        vec=emb.embed_documents([canonical_text(c.text) for c in ch])
        store.add_document(did,pdf.name,ch,vec); print(pdf.name,len(ch),flush=True)
    qs=[q for q in load_questions(Path("/home/user/m1-questions.jsonl")) if q.split=="dev" and q.category!="out_of_scope"]
    v50=VectorRetriever(store,emb,top_k=50); bm=BM25Index.from_store(store)
    hy=HybridRetriever(v50,bm,store,reranker=None,candidates=50,top_k=50,rrf_k=DOCS_QA_RRF_K)
    cands={}
    for q in qs:
        cands[q.id]=[h.chunk for h in hy.retrieve(q.text)]
    pickle.dump({"questions":qs,"cands":cands},C.open("wb"))
    print("saved",len(qs),"questions",flush=True)
if __name__=="__main__": main()
