> **Báo cáo gốc của subagent (tiếng Anh), audit ngày `2026-12-20`.** Giữ nguyên làm bằng chứng; số dòng (file:line) trỏ vào phiên bản tài liệu **trước** khi sửa (commit `1783622`). Bản tổng hợp tiếng Việt: [../2026-12-20-AUDIT-REPORT.md](../2026-12-20-AUDIT-REPORT.md). Số ADR trong báo cáo này khác repo: ADR-005 → ADR-006, ADR-006 → ADR-008, ADR-007 → ADR-007, ADR-008 → ADR-005, ADR-009 → ADR-009.

# 04 — Higher-ceiling ideas for `doc-understanding` (bold-ideas audit)

- **Date:** 2026-12-20
- **Scope:** read-only audit of `docs/01-PRD-AND-SCOPE.md`, `docs/02-ARCHITECTURE.md`, `docs/03-EVALUATION-AND-BENCHMARKS.md`, `docs/adr/ADR-001..004`, `docs/research/01..03`, plus targeted web evidence (primary sources, 2021–2026).
- **Nature of this document:** pre-code research. **No number here is a measurement of this repo.** Every number is the source's own, on the source's data (mostly English or MS MARCO), unless marked "computed".
- **Evidence levels:** **A** = independent replication or several peer-reviewed results · **B** = one peer-reviewed result or a strong vendor benchmark · **C** = self-reported preprint, model card or blog · **D** = my own reasoning, no direct source.

---

## 0. Executive summary

The current design (hybrid BM25 + dense → RRF → cross-encoder 20–30 → beat-1 snippet → small LLM beat-2, plus cache, precomputed QA pairs and a LightGBM router) is sound and conservative. Its ceiling is limited in four places:

1. **Where the CPU goes.** By R03's own arithmetic, one LLM answer costs 10–25 core-seconds, the reranker ~2 core-seconds, query encoding ~0.1 core-second. So ideas that shave the query encoder (static embeddings, tiny query encoders) are nearly worthless for cost; ideas that **avoid, shorten or speed up the LLM**, and that **shrink the reranker**, are where the money is.
2. **Where quality comes from.** The biggest documented quality lever for an in-domain corpus is **domain adaptation of retriever and reranker with synthetic queries generated from the corpus itself** (GPL, InPars, Promptagator family). The design generates QA pairs at ingest but uses them only as a cache. The same generation pass can feed five consumers (BM25 expansion, QA-bank retrieval, embedder/reranker fine-tuning, reranker distillation, router labels).
3. **What beat 1 shows.** Beat 1 is a "best passage with highlighted sentence". A fused **reader-reranker** (one encoder pass giving relevance + answer span + evidence sentences + answerability) can make beat 1 an actual short answer, give the router and refusal logic a strong signal for free, and cut the LLM prompt to the evidence sentences.
4. **Vietnamese input robustness.** Nothing in the design handles queries typed **without diacritics** or with Telex/VNI artefacts; a 2026 Vietnamese IR study names missing diacritics and typos as a main error source. This is the cheapest high-impact fix in the whole list, *if* real users type that way (unknown — must be checked).

Things I examined and **do not** recommend now: KV-cache precompute per chunk on CPU (storage ~14–28 MB per 256-token chunk for a 1.7B model; needs generator fine-tuning), synthetic continued pretraining (EntiGraph adds +2.25 points over RAG at very high cost), generative retrieval (unsolved at millions of passages), memory layers / knowledge modules, query-likelihood scoring with an LM at query time, and zero-shot English SPLADE/ColBERT (they lose to BM25 on Vietnamese).

Five ADR candidates (detail in §4): **(1)** a synthetic-query engine at ingest with five consumers; **(2)** a fused reader-reranker with span, evidence and answerability heads that replaces the LLM sufficiency check; **(3)** a Vietnamese query-normalisation and diacritic-insensitive lexical channel, with fusion re-tuned; **(4)** cache correctness (cache retrieval results; only a *verified* semantic answer cache with per-entry thresholds); **(5)** CPU generator acceleration (n-gram / prompt-lookup speculative decoding plus grammar-constrained citations, with a RAFT-distilled 0.6–1.7B generator as the follow-up).

---

## 1. Where the current design spends its budget (baseline for judging ideas)

Taken from `docs/02-ARCHITECTURE.md` §4 and R03 (design budgets, not measurements):

| Stage | Latency budget p95 | CPU per query (R03 estimate) | Lever size |
|---|---|---|---|
| Cache | 5 ms | ~0 | Hit rate is the lever |
| Query encoding (bge-m3 class, int8) | 30 ms | ~0.1 core-s | Small |
| BM25 + vector + RRF | 45 ms | small | Small at small tier; memory at large tier |
| Cross-encoder rerank 20–30 × ~192 tok | 150–250 ms | ~2 core-s | **Medium** (largest retrieval-side cost) |
| LLM prefill ~800 tok | 300–600 ms (on a 128-core socket); ~4 s on 4 vCPU (measured outside the repo, random weights) | part of 10–25 core-s | **Large** |
| LLM decode 100 tok | 1.5–3.5 s | part of 10–25 core-s | **Large** |

Consequences for ranking: a 50% LLM-avoidance gain is worth ~5–12 core-s per query; a 70% reranker cut is worth ~1.4 core-s; a 100× faster query encoder is worth ~0.1 core-s. Latency-wise, beat A is dominated by the reranker; beats B/C by prefill and decode.

---

## 2. Ideas, one by one

Format per idea: **What** · **Mechanism** · **Expected gain (sourced numbers)** · **Evidence** · **Cost/complexity** · **Risks** · **Vietnamese applicability** · **Cheap test on this project's eval set**. Scores used in §3: Gain G (1–5), probability of paying off here P (0–1), cost C (1–5); EV/cost = G×P/C.

### A. Shifting work to ingest time

#### A1. Synthetic-query engine at ingest ("generate once, use five times")
- **What:** one LLM pass per chunk at ingest produces N candidate questions (+ short answer + cited sentence), filtered by a relevance model, and feeds five consumers: (a) doc2query-- BM25 expansion (A2), (b) QA-bank retrieval (A3), (c) fine-tuning the embedder and reranker on the corpus (GPL-style), (d) teacher scores for distilling a tiny reranker (B4), (e) pseudo-labels for the LightGBM router and LambdaMART pre-filter (which ADR-003 says need labelled data the project does not have).
- **Mechanism:** synthetic (query, positive chunk) pairs + hard negatives mined from the current retriever + cross-encoder pseudo-labels (GPL) adapt the models to the corpus's vocabulary and question style.
- **Gain:** GPL reports **up to +9.3 nDCG@10** over an out-of-the-box dense retriever on six domain-specific datasets ([GPL, NAACL 2022](https://arxiv.org/abs/2112.07577v3)). Related InPars/Promptagator results point the same way. Also unblocks ADR-003 (router needs labels).
- **Evidence:** **A** for synthetic-query domain adaptation in English (several peer-reviewed papers); **D** for Vietnamese.
- **Cost:** generation is the main cost. Computed: 500k chunks × ~300 generated tokens on a local 1.7–4B model at ~28 tok/s per 4 vCPU ≈ 5.4 M 4-vCPU-seconds ≈ 4 days on one 64-core box (small tier). Medium tier (50M chunks) needs rented GPU batch time (ADR-002 already allows renting GPU for ingest) or sampling (generate for a stratified 5–10% of chunks; adaptation does not need every chunk). Training: hours on one GPU.
- **Risks:** generated questions are easier and more "lexical" than real ones (they copy chunk wording); fine-tuned models can over-fit to that style — guard with the held-out set of *real* questions. Generator quality in Vietnamese matters (use the best model allowed by Q5 offline).
- **Vietnamese:** applies directly; this is the standard recipe used by Vietnamese legal-retrieval teams (DRiLL fine-tunes on hard negatives; AITeamVN embeddings are bge-m3 fine-tuned on ~300k Vietnamese triples).
- **Cheap test:** generate 5 questions for every chunk of 200 documents, fine-tune the chosen embedder with MultipleNegativesRanking + mined negatives for 1 epoch, compare Recall@20 / nDCG@10 on `dev` against the zero-shot model. Go/no-go: ≥ +3 nDCG@10 with paired bootstrap CI excluding 0.

#### A2. doc2query-- (filtered document expansion for BM25)
- **What:** append the filtered generated questions to each chunk's BM25 field (separate field, lower weight).
- **Mechanism:** closes the vocabulary gap at ingest; query-time cost is unchanged (still BM25).
- **Gain:** docT5query raised MS MARCO MRR@10 from 0.184 (BM25) to 0.277 (Nogueira & Lin 2019, widely replicated). Filtering hallucinated expansions with a relevance model gives **up to +16% effectiveness, −23% query time, −33% index size** versus unfiltered Doc2Query ([Doc2Query--, ECIR 2023](https://arxiv.org/abs/2301.03266v3)).
- **Evidence:** **A** (English).
- **Cost:** low once A1 exists (one extra index field).
- **Risks:** expansions bias BM25 toward generator phrasing; index size grows if unfiltered.
- **Vietnamese:** applies; the expansion text goes through the same syllable/bigram analyser.
- **Cheap test:** same 200-document subset; BM25 with vs without the expansion field; Recall@20 of BM25 alone and of the hybrid.

#### A3. QA-bank as a first-class retrieval channel (PAQ / RePAQ pattern)
- **What:** the design already stores precomputed QA pairs, but treats them as a cache key. Instead, index the generated questions (dense + BM25) as their own retrieval channel; a high-confidence match returns the stored answer + citation in tens of milliseconds; otherwise back off to the normal pipeline.
- **Mechanism:** retrieval of question→question is easier than question→passage; a calibrated confidence decides when to trust it.
- **Gain:** PAQ/RePAQ: RePAQ "can be configured for speed, answering **over 1K questions per second**", matches recent retrieve-and-read models, and RePAQ + a reader as back-off is "**both more accurate and 2× faster** than the state-of-the-art model alone" ([PAQ, TACL 2021](https://arxiv.org/abs/2102.07033v1)).
- **Evidence:** **B** (one peer-reviewed system on open-domain English QA).
- **Cost:** medium (calibration + a confidence model; reuses A1).
- **Risks:** coverage — real user questions may not be paraphrases of generated ones; a wrong high-confidence answer is worse than a snippet. Bank size at large tier (10 Q/chunk × 500M chunks = 5B entries) is impractical — generate only for "head" sections, or after observing the query log.
- **Vietnamese:** generic.
- **Cheap test:** on `dev`, measure what fraction of real questions have a bank question with cosine ≥ τ whose answer is judged correct; plot precision vs coverage over τ. Go if ≥ 20% coverage at ≥ 95% precision.

#### A4. Structured extraction: tables → SQL/DuckDB, entity/clause "answer cards"
- **What:** at ingest, normalise each detected table into a typed relational table (DuckDB/SQLite) with provenance (doc, page, cell bbox); extract key facts per document type into an "answer card" (e.g., contract parties, dates, amounts, penalties). Questions routed as "table/number" are answered by (i) card lookup or (ii) a small text-to-SQL call whose output is ~30–60 tokens with a schema-only prompt.
- **Mechanism:** turns arithmetic and cell lookup — where free-text RAG over flattened tables is weakest — into exact computation; answers are templated with cell-level citations.
- **Gain:** TableRAG (schema + cell retrieval) reports state-of-the-art large-table understanding with much shorter prompts ([TableRAG, NeurIPS 2024](https://arxiv.org/abs/2410.04739v3); abstract gives no single number). Gain is concentrated on the "bảng và số liệu" slice of the eval set.
- **Evidence:** **B** for table-RAG in English; **D** for this corpus (depends on Q4 — document types are unknown).
- **Cost:** high: table structure recovery from Vietnamese scans is the hard part (parser choice in M1 decides it), plus per-doc-type card schemas.
- **Risks:** extraction errors become confidently wrong answers; schema sprawl across heterogeneous documents.
- **Vietnamese:** number formats (`1.234.567,89`), dates (`ngày 20 tháng 12 năm 2026`) and units need a Vietnamese normaliser.
- **Cheap test:** after M1, take the table/number slice of `dev`; hand-build tables for those documents; compare answer accuracy of "LLM over retrieved chunk" vs "SQL over extracted table" — this bounds the gain before building extraction.

### B. Cheaper, stronger retrieval and reranking on CPU

#### B1. Diacritic-insensitive + typo-robust lexical channel (Vietnamese-specific)
- **What:** index every chunk twice in BM25: accented syllables (+ bigrams) and **accent-stripped** syllables (+ bigrams). At query time: Unicode NFC + tone-mark placement normalisation (`hoà`/`hòa`), Telex/VNI artefact repair, detect "query typed without diacritics" (e.g., share of syllables without any Vietnamese diacritic); if so, query the stripped field with higher weight and optionally run a small diacritic-restoration model to also query the accented field and the dense encoder.
- **Mechanism:** without diacritics, `ban` matches bàn/bán/bạn/bản/bận; stripped-field matching recovers recall and bigrams recover much of the precision.
- **Gain:** the 2026 Vietnamese IR study ([Nguyen & Quan, EACL 2026 Findings](https://aclanthology.org/2026.findings-eacl.110v2.pdf)) names "spelling variation, typos, and missing diacritics" as a main degradation source and shows an unaccented query failing; no numeric ablation exists. The practical issue is well known in Vietnamese search engineering (e.g., the [Discourse discussion](https://meta.discourse.org/t/do-not-strip-diacritics-for-search-in-vietnamese/96050)). Gain is ~0 if users always type accented text, and potentially very large (recall collapse avoided) if a meaningful share do not.
- **Evidence:** **C** (error analysis + practice); size of effect **D**.
- **Cost:** very low (one analyser, one field, a few rules; a restoration model is optional).
- **Risks:** stripped field adds false matches (bigrams mitigate); index size +~40%.
- **Vietnamese:** this *is* the Vietnamese item.
- **Cheap test:** create `dev-unaccented` (strip diacritics from the real `dev` questions) and `dev-typo` (inject 1 Telex error per question). Measure Recall@20 drop for BM25, dense, hybrid, with and without the stripped field. Also log the share of unaccented questions in any pilot traffic — that number decides priority.

#### B2. Re-tune fusion: weighted linear fusion vs RRF
- **What:** replace fixed RRF with normalised linear fusion (dense weight α) tuned on `dev`; keep RRF as fallback.
- **Gain:** on ten Vietnamese datasets, "BM25 linear fusion (α-weighted) consistently beats standalone lexical or dense retrieval", best α ≈ 0.6–0.8; e.g., VlogQA MRR@10 29.86 → 37.73 when adding BM25 to a Vietnamese dense model ([EACL 2026 Findings](https://aclanthology.org/2026.findings-eacl.110v2.pdf)). That paper did not compare to RRF directly.
- **Evidence:** **B** (single peer-reviewed, Vietnamese).
- **Cost:** trivial; one parameter (counts against the "max 3 tuning rounds" rule — register α grid up front).
- **Risks:** α over-fits `dev`; score normalisation must be stable across shards.
- **Cheap test:** RRF(k=60) vs linear α∈{0.5,0.6,0.7,0.8} on `dev`, nDCG@10 and Recall@20 before rerank.

#### B3. Word segmentation vs syllable n-grams (ablation, not a bet)
- **What:** add a word-segmented BM25 field (RDRsegmenter/VnCoreNLP at ingest; < 1 ms at query) beside syllable + bigram.
- **Gain:** unknown for BM25. The only direct Vietnamese comparison found covers dense models: word-level input helped PhoBERT (Recall@20 0.951 → 0.967 in the full system) but hurt ViBERT ([Multi-stage IR for Vietnamese legal texts, 2022](https://arxiv.org/pdf/2209.14494v2.pdf)). R03 already notes no BM25 study exists.
- **Evidence:** **C/D**.
- **Cost:** low. **Risk:** segmentation errors on domain terms; three fields complicate fusion.
- **Cheap test:** BM25 syllable+bigram vs word-segmented vs both on `dev`; keep the cheaper if within CI.

#### B4. Distilled tiny Vietnamese reranker (cross-architecture knowledge distillation)
- **What:** use the best (slow) cross-encoder — bge-reranker-v2-m3 / AITeamVN Vietnamese_Reranker / ViRanker / Qwen3-Reranker — as teacher on A1's synthetic queries + real `dev`-like queries, and distil into a 6–12-layer multilingual MiniLM-class student (~100M params; e.g., `mmarco-mMiniLMv2-L12-H384`, which was trained on mMARCO, whose 14 languages include Vietnamese).
- **Mechanism:** Margin-MSE distillation from a large cross-encoder (Hofstätter et al. 2020, widely reused) keeps most of the teacher's quality at a fraction of the FLOPs; FLOPs per pair scale roughly with layers × hidden².
- **Gain:** computed: a 12-layer/384-hidden student does ~1/10 of the FLOPs of a 24-layer/1024-hidden XLM-R-large-class reranker per pair, so the 150–250 ms rerank stage could drop to ~20–50 ms on the same cores, or rerank 2–3× more candidates in the same budget. Quality retained: unknown for Vietnamese; English KD typically retains most of the teacher's MRR. For reference, ViRanker reports MMARCO-VI NDCG@10 0.730 vs 0.687 for bge-reranker-v2-m3 ([ViRanker, 2025](https://arxiv.org/pdf/2509.09131)) — Vietnamese-specific training helps.
- **Evidence:** **A** for cross-architecture KD in English; **D** for Vietnamese size/quality trade-off.
- **Cost:** medium (teacher scoring is an offline batch; training hours on one GPU).
- **Risks:** students degrade more on out-of-distribution questions ("5–15% drop on unseen queries" for rerankers in general, R02); distil on *corpus* queries to mitigate.
- **Cheap test:** teacher vs student nDCG@10 on `dev` reranking the same top-50; ms per 20 pairs on the target CPU. Go if student ≥ 97% of teacher nDCG@10 at ≤ 30% of latency.

#### B5. Late-interaction reranking stage (BGE-M3 multi-vector) with token pooling
- **What:** store BGE-M3's per-token ("colbert") vectors for every chunk on SSD, binarised and token-pooled; at query time BGE-M3's single forward pass already yields the query's token vectors; MaxSim-rerank the top 200 to 8–10, then cross-encode only those.
- **Gain:** MaxSim is cheap (R03 cites LIRK-Bench: MaxSim ≈ 0.4% of time). BGE-M3 multi-vector beats dense on MIRACL average (70.5 vs 69.2 nDCG@10) **but on Vietnamese MKQA it is flat: Recall@100 76.7 vs 76.6** ([BGE-M3](https://arxiv.org/html/2402.03216v4)). Token pooling removes ~50% of vectors with "virtually no degradation", 66–75% with < 5% loss on most datasets ([Clavié et al. 2024](https://arxiv.org/abs/2409.14683)). MUVERA makes multi-vector *first-stage* search ~90% lower latency and ~10% higher recall than PLAID on BEIR ([Google, NeurIPS 2024](https://research.google/blog/muvera-making-multi-vector-retrieval-as-fast-as-single-vector-search/)).
- **Evidence:** **B** (BGE-M3, MUVERA peer-reviewed); **C** for pooling; Vietnamese gain **D** (weak signal so far).
- **Cost:** medium-high. Computed storage: 1024-dim fp16 = 2 KB/token; 256 tokens/chunk → 512 KB/chunk; binarised (128 B/token) + pool ×2 → ~16 KB/chunk → ~8 GB for 500k chunks, ~0.8 TB for 50M chunks (SSD only).
- **Risks:** Vietnamese recall gain may be zero; the true question is whether MaxSim → cross-encoder on top-8 matches cross-encoder on top-30. Avoid `jina-colbert-v2` for production: its licence is non-commercial (CC BY-NC 4.0, check before use), and Vietnamese was not in its triplet training data ([paper](https://arxiv.org/html/2408.16672v3)).
- **Cheap test:** on `dev`, compare (i) cross-encoder on top-30, (ii) MaxSim top-200→8 then cross-encoder, (iii) MaxSim alone; record nDCG@10 and rerank ms.

#### B6. Learned sparse retrieval (inference-free / doc-only, BGE-M3 sparse, SPLADE)
- **What:** replace or augment BM25 with learned term weights. "Inference-free" variants put the model only on the document side; the query side is a tokenizer + weight lookup, i.e. BM25-like query cost.
- **Gain:** OpenSearch's multilingual inference-free model: MIRACL avg nDCG@10 **0.629 vs BM25 0.305**, but its 15 languages **do not include Vietnamese** ([model card](https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-multilingual-v1)). Seismic serves learned-sparse vectors at **sub-millisecond** per query single-threaded, 1–2 orders faster than prior inverted-index methods ([SIGIR 2024](https://arxiv.org/abs/2404.18812v1)). But on Vietnamese, zero-shot English `splade-v3` and `colbertv2.0` **lost to BM25 on every dataset** (e.g., UIT-ViQuAD MRR@10: BM25 78.09, ColBERT 58.26, SPLADE 53.57) ([EACL 2026 Findings](https://aclanthology.org/2026.findings-eacl.110v2.pdf)). BGE-M3 sparse on Vietnamese MKQA: Recall@100 51.8 vs BM25 46.6.
- **Evidence:** **B** for the method; **D** that a Vietnamese inference-free model can be trained to beat BM25+bigram here.
- **Cost:** high (train a Vietnamese doc-side expansion model; serving infra if not using OpenSearch).
- **Risks:** largest research risk in the retrieval section; overlaps with A2 (doc2query-- gives much of the same "expansion at ingest" benefit with plain BM25).
- **Cheap test:** BGE-M3 sparse weights as an extra field vs BM25 syllable+bigram on `dev` (no training). Only if that wins, consider training an inference-free Vietnamese model.

#### B7. Binary + Matryoshka cascade (already in design — confirm per model)
- **Gain:** binary + int8 rescoring retains ~96% of retrieval quality, 32× less memory, ~25× faster exact search on CPU (mean over MTEB retrieval); int8 alone ~99% with rescoring, ~3.7× faster ([HF blog, 2024](https://huggingface.co/blog/embedding-quantization)). Caveat in the same source: some models (e5-base-v2) lose much more under binarisation.
- **Evidence:** **B/C** (vendor benchmark, widely reproduced in vector DBs).
- **Action:** keep; make "recall@100 binary-with-rescore ≥ 0.98 × float on `dev`" an explicit gate per candidate embedder (multilingual-e5 family is the at-risk one).

#### B8. Static embeddings (model2vec / StaticEmbedding) and tiny asymmetric query encoders
- **What:** distil the chosen Vietnamese embedder into (a) a static token-embedding model, or (b) a 2-layer query-only student aligned to the frozen document embeddings.
- **Gain:** static multilingual model is ~125× faster on CPU than multilingual-e5-small but is **similarity-only** (~8% below mE5-small); the static *retrieval* model is English-only and retains ~87% of all-mpnet's NanoBEIR nDCG@10 ([HF blog](https://huggingface.co/blog/static-embeddings)). A 2-layer query encoder retains **92.5%** of the full dual encoder on BEIR ([SustaiNLP 2023](https://arxiv.org/abs/2306.11550v1)).
- **Evidence:** **B/C**.
- **Honest judgement:** saves ~25 ms and ~0.1 core-s per query — < 1% of the per-query CPU once an LLM is called. Only worth it for **typing-time retrieval** (E2) or browser-side encoding (E4), where encoding happens on every keystroke.
- **Cheap test:** model2vec-distil the chosen embedder (minutes), measure Recall@100 as a *first stage* followed by the normal reranker; if end nDCG@10 is within CI, it is usable for E2.

#### B9. Query-likelihood with small LMs at query time
- **Judgement:** score = P(query | chunk) needs an LM forward pass per candidate; on CPU that is the cost of the reranker or worse. The ingest-side equivalent is doc2query (A2). **Reject for the online path.** Evidence for QL rerankers is real (C/B), but the CPU arithmetic kills it.

### C. Removing, shrinking or speeding up the LLM

#### C1. Fused reader-reranker (relevance + answer span + evidence sentences + answerability in one pass)
- **What:** fine-tune the reranker (or its distilled student, B4) with extra heads: (i) start/end span of the short answer, (ii) per-sentence evidence mask (Provence-style), (iii) "no answer in this passage" probability. One forward pass over the 20–30 candidates already computed for reranking produces all four.
- **Mechanism:** Provence shows a cross-encoder can do reranking and sentence pruning from the same input at "zero cost" with little-to-no drop in either task ([Provence, ICLR 2025](https://huggingface.co/blog/nadiinchi/provence)); XProvence is the multilingual (BGE-M3-based) version (R02). Extractive span + unanswerable heads are standard MRC; on Vietnamese UIT-ViQuAD 2.0 the best systems (XLM-R ensembles) reach **77.24 F1** on the private test vs human 82.85, and ~**92.65 F1 on unanswerable** questions ([VLSP 2021 ViMRC](https://arxiv.org/html/2203.11400v3)).
- **Gain:** (a) beat 1 shows a *short answer span* with page citation, not only a highlighted sentence — many lookup questions then need no LLM; (b) the answerability head replaces the design's "sufficient context" decision model, which R03 estimates at **0.5–2 s on 4 vCPU**, with ~0 extra ms; (c) gives the LightGBM router a strong feature (max span confidence, answerability); (d) evidence mask yields a pruned prompt (C3).
- **Evidence:** **B** (Provence peer-reviewed; MRC heads mature); fused 4-head model on Vietnamese **D**.
- **Cost:** medium: needs span/evidence/answerability labels → A1 generates question + answer + cited sentence, which are exactly these labels; plus UIT-ViQuAD 2.0 for unanswerables.
- **Risks:** multi-task training can hurt rerank quality (Provence uses self-distillation to protect it); span extraction fails on synthesis questions (that is the router's job to send them to the LLM).
- **Vietnamese:** XLM-R/BGE-M3 backbones already strong on Vietnamese MRC.
- **Cheap test (before any training):** run an off-the-shelf Vietnamese extractive QA model (XLM-R fine-tuned on UIT-ViQuAD) on the top-1/top-3 reranked passages of `dev` lookup questions; measure answer accuracy and the "no-answer" precision on the unanswerable slice. If lookup-question accuracy is high, beat 1 can carry the answer.

#### C2. Copy-heavy speculative decoding (prompt lookup / n-gram drafting, LLMA)
- **What:** enable n-gram / prompt-lookup speculative decoding in the generator (llama.cpp has n-gram-based speculative modes; vLLM `[ngram]`; HF `prompt_lookup_num_tokens`). Drafts are copied from the retrieved passages; the model verifies k tokens per forward pass. Output is identical to greedy decoding.
- **Mechanism:** grounded answers copy long spans from context; verification of k drafted tokens costs about one weight-read. On CPU, decode of a 1.7–4B model is memory-bandwidth-bound, so verifying several tokens per weight-read should transfer well at low concurrency (my reasoning).
- **Gain:** LLMA: **> 2× speed-up, lossless** when output overlaps a reference ([Microsoft, 2023](https://arxiv.org/abs/2304.04487)); prompt lookup: **~2.4× average** on context-QA and summarisation, 2–4× on input-grounded tasks — measured on an A100, single user ([repo](https://www.github.com/apoorvumang/prompt-lookup-decoding)). R03 cites DFlash 3.9× on vLLM-CPU (Intel, self-reported). Could bring beat C from 1.5–4 s to roughly 0.8–2 s for extractive-style answers.
- **Evidence:** **B/C** on GPU; **D** on CPU.
- **Cost:** very low (a flag).
- **Risks:** gains shrink with batching/concurrency and with abstractive answers; Vietnamese syllable tokens in Qwen tokenizers are several tokens each, which actually *helps* copying (longer exact n-gram matches).
- **Cheap test:** on the target CPU, run 50 `dev` prompts with the M3 generator, n-gram speculation off/on; record tokens/s, acceptance rate, and assert identical outputs at temperature 0.

#### C3. Evidence-sentence prompts (shrink prefill)
- **What:** build the LLM prompt from the evidence sentences selected by C1 (or by the existing "highlight" step) plus section titles, not from 3–5 full chunks: ~150–300 tokens instead of ~800.
- **Gain:** prefill time is roughly linear in prompt tokens on CPU (R03), so 2.5–5× less prefill; prefill is the dominant part of TTFT (300–600 ms on a 128-core socket; ~4 s on 4 vCPU in R03's random-weight test). Provence/XProvence report 50–80% context removed with little loss (R02).
- **Evidence:** **B** for pruning quality; the warning in R02 also applies: **35.7%** of correct answers became wrong after compression in one 2026 study ([Compression Is Not Evaluation-Neutral](https://arxiv.org/pdf/2606.21807)).
- **Cost:** low if C1 exists; otherwise sentence scores from the current reranker are a weaker proxy.
- **Cheap test:** faithfulness and answer correctness on `dev` with full chunks vs evidence-sentence prompts, same generator and prompt hash; plus measured TTFT.

#### C4. Grammar-constrained citation decoding
- **What:** use llama.cpp GBNF grammars (or equivalent) so each answer sentence must end with a citation token drawn from the set of passage IDs actually in the prompt (`[d12:p7]`), and "Không tìm thấy trong tài liệu" is an allowed whole answer.
- **Gain:** syntactically valid citations become guaranteed (the PRD goal "every LLM answer cites page/passage"); invalid/hallucinated citation IDs drop to zero by construction. It does not guarantee the cited passage supports the sentence (still measure faithfulness).
- **Evidence:** **C** (feature exists; effect on answer quality is not well studied); **D** for net effect.
- **Cost:** very low. **Risk:** grammar constraints can degrade fluency for small models or slow sampling slightly.
- **Cheap test:** citation-validity rate and faithfulness on `dev`, grammar on/off.

#### C5. Corpus-specific distilled generator (RAFT-style fine-tune of a 0.6–1.7B model)
- **What:** generate teacher answers (strong model, offline; respects Q5) for A1's questions with gold + distractor passages, fine-tune Qwen3-0.6B/1.7B (or Vi-Qwen2-1.5B-RAG) to answer *from the given context*, cite, and refuse. This is fine-tuning for **format, grounding and refusal**, not for knowledge — consistent with the PRD non-goal's rationale ("don't fine-tune to inject knowledge").
- **Gain:** RAFT on LLaMA2-7B: PubMed 73.3 vs 58.8 (base + RAG), HotpotQA 35.3 vs 0.03, TorchHub 85.0 vs 8.6, often above GPT-3.5 + RAG ([RAFT, 2024](https://arxiv.org/html/2403.10131v2)). For this project the value is that a fine-tuned **smaller** model may match an untuned larger one → prefill and decode cost scale ~linearly with parameters (1.7B → 0.6B ≈ 2.5–3× cheaper).
- **Evidence:** **B** (peer-reviewed, English domains); **D** for Vietnamese at 0.6B (R03 notes Qwen3-0.6B's Vietnamese is clearly weaker than 1.7B/4B).
- **Cost:** medium-high (teacher generation, SFT, a re-train cadence when corpus changes — though grounding skill transfers to new documents, so re-training is rarely needed).
- **Risks:** small models' Vietnamese fluency ceiling; over-refusal.
- **Cheap test:** SFT Qwen3-1.7B on ~5k A1 examples (LoRA, hours); compare to base 1.7B and 4B on `dev` faithfulness, correctness, correct-refusal and TTFT.

#### C6. KV-cache precompute per chunk (TurboRAG, CacheBlend, APE, Block-Attention) — on CPU
- **What:** precompute and store the KV cache of each chunk; at query time load and concatenate instead of prefilling.
- **Gain (GPU):** Block-Attention: TTFT −48% at 512 tokens, −71% at 1K, −98.7% at 32K; accuracy within ~1–2.5 points of full attention **after** block fine-tuning, but average drops from ~66% to ~50% **without** fine-tuning ([Block-Attention, ICLR 2025](https://arxiv.org/html/2409.15355v5)). TurboRAG 8.6× TTFT (needs fine-tuning); CacheBlend 2.2–3.3× (recompute a subset of tokens).
- **CPU arithmetic (computed, verify against the model config):** Qwen3-1.7B (28 layers, 8 KV heads, head dim 128) needs ~112 KB of fp16 KV per token (~56 KB at q8): 14–28 MB per 256-token chunk → **7–14 TB for 500k chunks**. Only feasible for a hot set (e.g., top 1% chunks ≈ 70–140 GB on NVMe). Loading 5 hot chunks (~70–140 MB) from NVMe ≈ 25–50 ms vs ~1,300-token prefill of 0.3–4 s → large TTFT gain *for hot chunks only*.
- **Evidence:** **B** on GPU; **D** on CPU (no CPU measurement found; llama.cpp supports per-sequence state save/load and KV shifting, but multi-chunk concatenation with RoPE re-positioning is custom engineering).
- **Judgement:** low EV now: needs generator fine-tuning (conflicts with C5 cadence), custom runtime work, and only helps the hot set — which the answer cache and QA bank already serve. Revisit only if C3 + C2 + C5 still miss beat B and traffic is very skewed.

#### C7. Tiny encoder-decoder generator (ViT5/mT5-base FiD)
- **What:** Fusion-in-Decoder with a ~250M encoder-decoder (ViT5-base) trained on teacher answers: encoders run per passage in parallel, decoder is tiny.
- **Gain:** FiD-base was within ~3 EM of FiD-large on NQ (Izacard & Grave 2021); CPU cost per token ~10× below a 1.7B decoder (computed from parameter count).
- **Evidence:** **B** (English); **D** for Vietnamese answer quality and citation behaviour.
- **Judgement:** a legitimate "remove the LLM" path, but answers will be shorter and less fluent than Qwen3-1.7B, and refusal/citation must be trained in. Only after C5 shows the generator is the bottleneck.

#### C8. Sentence-level answer selection + templated answers (LLM-free beat 2 for lookup questions)
- **What:** for question types "who/when/how much/which article", fill a Vietnamese template from C1's span + document metadata ("Theo {tài liệu}, trang {p}: {span}.").
- **Evidence:** **D**. **Cost:** low after C1. **Test:** user-facing A/B later; offline, judge correctness of templated answers on the lookup slice.

### D. Document-specific training / parametric knowledge

#### D1. Synthetic continued pretraining (EntiGraph)
- Gain: closed-book QuALITY 39.5% → 56.2% (Llama-3-8B, 455M synthetic tokens from a 1.3M-token corpus via GPT-4-turbo); **with RAG: 60.35% → 62.60% (+2.25)** ([EntiGraph, ICLR 2025](https://arxiv.org/html/2409.07431v2)). Evidence **B**. Cost (computed): synthetic tokens ≈ 350× corpus size → 500k chunks × ~250 words ≈ ~200M tokens → ~70B synthetic tokens to generate and train on, even at the small tier; plus re-training when documents change. **Reject**: tiny gain over RAG, no citations, huge cost.

#### D2. RAFT / self-tuning — see C5 (adopt the grounding part, not knowledge injection).

#### D3. Memory layers, knowledge modules (deep context distillation), plug-in LoRAs per document
- Evidence **C** (2024–2025 preprints), no CPU or Vietnamese results, no citation story. **Reject for now.**

#### D4. Generative retrieval (DSI-style doc-ID generation)
- Competitive on small corpora, but "scaling to millions of passages remains an important and unsolved challenge" ([Pradeep et al., EMNLP 2023](https://arxiv.org/abs/2305.11841)); also incompatible with frequent document updates. **Reject.**

### E. Systems ideas

#### E1. Cache correctness: retrieval-result cache + *verified* semantic answer cache
- **What:** (i) exact cache keyed by normalised query (B1 normalisation) → caches *top-k IDs + scores*, which is safe because beat 1 is recomputed from current chunks and invalidated by document version; (ii) semantic **answer** cache only with per-entry learned thresholds and a target error bound, not one global cosine threshold; (iii) invalidation by doc-version in every cache entry.
- **Gain/evidence:** static-threshold semantic caches show error rising with the number of cached prompts; vCache's per-entry thresholds give **up to 12.5× higher hit rate and up to 26× lower error** on its LM-Arena benchmark, with realised error under the user bound ([vCache, ICLR 2026](https://arxiv.org/html/2502.03771v5)). The design's "56% hit rate at 0.95" (AWS replay) is an upper bound on a chat workload, and its error was not reported.
- **Evidence:** **B**. **Cost:** low-medium. **Risk:** a wrong cached answer about a contract or a law is a serious failure — measure error, not only hit rate.
- **Vietnamese:** near-duplicate Vietnamese questions differing in a number or a negation ("có được" vs "không được") are a known trap for cosine thresholds; include such pairs in the test.
- **Cheap test:** build 300 paraphrase pairs + 300 hard-negative pairs (one number/negation changed) from `dev`; plot cache precision vs hit rate for global threshold vs per-entry thresholds.

#### E2. Retrieval while the user types + question autocomplete from the QA bank
- **What:** on each pause (~150 ms debounce) run cheap retrieval (static/BM25) and prefetch candidates; offer autocomplete suggestions drawn from the QA bank (A3) and from frequent past questions, so many users *select* a question whose answer is precomputed.
- **Gain:** perceived beat-A latency near zero for many queries; converts open-ended phrasing into exact cache/QA-bank hits (raises hit rate, the biggest CPU lever after the router).
- **Evidence:** **D** (common practice in web search; no study on document QA found).
- **Cost:** low-medium (front-end + rate limiting). **Risk:** extra load from abandoned prefixes (budget it: only BM25 + static encoder on prefixes, never rerank/LLM); suggestions may steer users toward questions the corpus answers well (that is mostly a feature).
- **Cheap test:** offline — replay `dev` questions prefix by prefix and measure at what prefix length the final top-1 is already in the prefetched top-20; online — later pilot.

#### E3. Query-log clustering and off-peak pre-warming
- **What:** cluster logged questions nightly; for the top clusters without cached answers, precompute answers off-peak (LLM time is cheapest when idle).
- **Evidence:** **D**. **Cost:** low. Pairs with E1/E2; depends on query repetition rate (unknown, Q2).

#### E4. Edge/browser-side computation
- **What:** normalisation, diacritic detection and a static query embedding in the browser (WASM/WebGPU).
- **Judgement:** saves server CPU that is already small (§1); adds model distribution and versioning complexity; **low EV**. Only revisit for an offline/mobile product.

#### E5. Near-duplicate collapse at ingest
- **What:** MinHash/SimHash dedup of chunks and documents (versions, copies, templates); keep one canonical chunk + a list of source locations.
- **Gain:** smaller index, fewer duplicate candidates wasting reranker slots and LLM context, cleaner citations. Size depends on the corpus: enterprise document sets often contain many versions/copies (no source found for Vietnamese PDFs).
- **Evidence:** **C/D**. **Cost:** low. **Test:** duplicate rate at Jaccard ≥ 0.9 on the M1 corpus sample; count how often top-20 contains near-duplicates.

#### E6. Engine choices (Tantivy/Lucene block-max WAND, Seismic, MUVERA)
- Already covered by R03 (BM25 4.3 ms on 300k with bm25s; Lucene 10.3 ≈ Tantivy). Seismic matters only if B6 succeeds; MUVERA only if B5 is promoted to first stage. No change recommended.

---

## 3. Ranking (EV/cost = Gain × P ÷ Cost)

G = gain 1–5, P = probability it pays off on this project, C = cost 1–5. Ordering is my judgement from the evidence above; ties broken toward ideas that unlock others.

| Rank | Idea | G | P | C | EV/C | Evidence | Main target |
|---|---|---|---|---|---|---|---|
| 1 | **B1** Diacritic-insensitive + typo-robust lexical channel | 3 | 0.8 | 1 | **2.40** | C (size D) | Quality (recall on unaccented queries) |
| 2 | **C2** n-gram / prompt-lookup speculative decoding | 3 | 0.6 | 1 | **1.80** | B/C GPU, D CPU | Beat C latency, LLM core-s |
| 3 | B7 Binary + MRL cascade with per-model recall gate *(already in design)* | 2 | 0.8 | 1 | 1.60 | B/C | Memory at large tier |
| 4 | **C4** Grammar-constrained citations | 2 | 0.7 | 1 | **1.40** | C/D | Citation validity |
| 5 | **B2** Tuned linear fusion vs RRF | 2 | 0.6 | 1 | **1.20** | B (Vietnamese) | Quality |
| 6 | **E5** Near-duplicate collapse | 2 | 0.6 | 1 | **1.20** | C/D | Index size, rerank/LLM slots |
| 7 | **A1** Synthetic-query engine (5 consumers) | 5 | 0.7 | 3 | **1.17** | A (EN) | Quality ceiling + enabler of A2/A3/B4/C1/C5/router |
| 8 | **E1** Retrieval cache + verified semantic answer cache | 3 | 0.7 | 2 | **1.05** | B | CPU (safe hit rate), correctness |
| 9 | **C3** Evidence-sentence prompts | 4 | 0.5 | 2 | **1.00** | B (with caution) | TTFT / prefill core-s |
| 10 | **A2** doc2query-- | 3 | 0.6 | 2 | **0.90** | A (EN) | Quality, no query-time cost |
| 11 | **B4** Distilled tiny Vietnamese reranker | 4 | 0.6 | 3 | **0.80** | A (EN) / D (vi) | Beat A latency, rerank core-s |
| 12 | E2 Typing-time retrieval + autocomplete from QA bank | 3 | 0.5 | 2 | 0.75 | D | Perceived latency, hit rate |
| 13 | **C1** Fused reader-reranker (span/evidence/answerability) | 4 | 0.55 | 3 | 0.73 | B / D fused | Beat 1 = answer; replaces 0.5–2 s sufficiency check; router signal |
| 14 | A3 QA bank as retrieval channel (RePAQ) | 4 | 0.5 | 3 | 0.67 | B | LLM avoidance |
| 15 | B3 Word-segmentation ablation | 1.5 | 0.4 | 1 | 0.60 | C/D | Quality (small) |
| 16 | C5 RAFT-distilled 0.6–1.7B generator | 4 | 0.5 | 4 | 0.50 | B / D | LLM core-s, refusal, citations |
| 17 | E3 Query-log pre-warming | 2 | 0.5 | 2 | 0.50 | D | Hit rate |
| 18 | B8b Asymmetric 2-layer query encoder | 1.5 | 0.6 | 2 | 0.45 | B | Encoding ms (small) |
| 19 | A4 Tables → SQL / answer cards | 4 | 0.4 | 4 | 0.40 | B / D | Table & number questions |
| 20 | B8a Static embeddings (model2vec) | 1.5 | 0.5 | 2 | 0.38 | C | Encoding ms; enables E2 |
| 21 | B5 BGE-M3 late-interaction rerank + token pooling | 2.5 | 0.4 | 3 | 0.33 | B / D (vi flat) | Rerank cost |
| 22 | B6 Learned sparse (train Vietnamese inference-free) | 3 | 0.35 | 4 | 0.26 | B / D | Quality at BM25 cost |
| 23 | C7 ViT5 FiD tiny generator | 3 | 0.3 | 4 | 0.23 | B / D | LLM removal |
| 24 | C6 KV-cache precompute on CPU | 3 | 0.25 | 4 | 0.19 | B GPU / D CPU | TTFT (hot set only) |
| 25 | E4 Browser-side compute | 1.5 | 0.3 | 3 | 0.15 | D | Small |
| 26 | C8 Templated answers | 2 | 0.5 | 1* | (after C1) | D | LLM avoidance on lookups |
| 27 | B9 Query-likelihood at query time | 1 | 0.2 | 3 | 0.07 | C/B | Rejected on CPU |
| 28 | D1 EntiGraph synthetic CPT | 1 | 0.3 | 5 | 0.06 | B | Rejected |
| 29 | D3 Memory layers / knowledge modules | 1 | 0.15 | 5 | 0.03 | C | Rejected |
| 30 | D4 Generative retrieval | 1 | 0.05 | 5 | 0.01 | B (negative) | Rejected |

\*C8 is nearly free once C1 exists; not ranked independently.

**Reading the ranking honestly.** EV/cost favours cheap configuration wins (ranks 1–6). The *ceiling-raising* items are A1, C1, A3 and C5: they rank lower only because they cost more, and A1 is a prerequisite for most of them. A sensible sequence is therefore: cheap wins inside M1–M2 (B1, B2, B3, E5, B7 gate), A1 in M2, then B4/A2/C1 on top of A1, and C2/C3/C4 in M3, with C5/A3 in M4.

**Interaction effects.** C1 + C3 + C8 together turn the router from "guess whether the LLM is needed" into "the reader already found a confident span / reports no answer"; that is the largest plausible LLM-avoidance gain in this list (D-level until tested). A1 is the single dependency for A2, A3, B4, C1 labels, C5 data and ADR-003's router labels.

---

## 4. ADR candidates (write now)

Numbering continues the repo's ADR-001..004. Each would be **Proposed**, with go/no-go gates on `dev` per `docs/03` (≤ 3 tuning rounds, thresholds registered before the run).

### ADR-005 — Synthetic-query engine at ingest with five consumers
- **Decision:** at ingest, generate per chunk 3–10 Vietnamese questions with short answer + cited sentence (offline model chosen under Q5; GPU rental allowed for ingest per ADR-002); filter with the reranker (doc2query-- style); store with provenance and doc version. Consumers: (1) BM25 expansion field (A2), (2) QA-bank retrieval channel (A3), (3) embedder/reranker domain adaptation (A1), (4) teacher scores for a distilled reranker (B4), (5) pseudo-labels for the LightGBM router and LambdaMART pre-filter (ADR-003). Medium/large tier: generate for a stratified sample, not every chunk.
- **Changes:** replaces "precomputed QA pairs = cache only" in `02-ARCHITECTURE.md` §3 step 6; resolves ADR-003's missing-labels dependency.
- **Gate:** domain-adapted retriever ≥ +3 nDCG@10 on real `dev` questions; held-out real questions only for final claims (synthetic questions never enter `dev`/`held-out`).

### ADR-006 — Fused reader-reranker; beat 1 carries an answer span; answerability replaces the LLM sufficiency check
- **Decision:** the reranker (or its distilled student) gets span, evidence-sentence and answerability heads (Provence-style training with self-distillation to protect ranking). Beat 1 shows the short answer span + page when confidence ≥ τ; the router uses span confidence and answerability as features; the LLM prompt is built from evidence sentences (C3); the "sufficient context" decision model in ADR-003 §3 (0.5–2 s on 4 vCPU per R03) is dropped unless the head underperforms it.
- **Gate:** lookup-slice answer accuracy of beat 1; correct-refusal on the unanswerable slice ≥ the decision-model baseline; nDCG@10 drop ≤ 1 point vs the plain reranker; faithfulness with evidence-sentence prompts not lower than full chunks (because of the 35.7% compression warning).

### ADR-007 — Vietnamese query normalisation and diacritic-insensitive lexical channel
- **Decision:** NFC + tone-mark normalisation, Telex/VNI repair; dual BM25 fields (accented and accent-stripped syllables + bigrams); unaccented-query detection with field re-weighting; optional diacritic restoration before the dense encoder; fusion re-tuned (linear α vs RRF, B2); word-segmented field only if the ablation (B3) wins.
- **Changes:** `02-ARCHITECTURE.md` §4 "Chuẩn hóa + tách âm tiết" row; `03-EVALUATION` adds `dev-unaccented` and `dev-typo` slices (derived, not new questions).
- **Gate:** on `dev-unaccented`, hybrid Recall@20 recovers ≥ 90% of the accented-query value; no loss on accented `dev`.

### ADR-008 — Cache correctness: cache retrieval results freely, cache answers only with verified per-entry thresholds
- **Decision:** exact retrieval-result cache keyed on normalised query + index version; semantic answer cache only with per-entry learned thresholds and a stated maximum error rate (vCache-style), doc-version invalidation on every entry, and a hard-negative test set (numbers, negations, article numbers). No single global cosine threshold.
- **Gate:** measured cache error ≤ the registered bound (e.g., 1%) on paraphrase/hard-negative pairs before enabling; report hit rate *and* error in the Ledger.

### ADR-009 — CPU generator acceleration stack
- **Decision:** default generator runs with n-gram / prompt-lookup speculative decoding (lossless at temperature 0) and a GBNF grammar that forces per-sentence citations from the prompt's passage IDs or an explicit "not found" answer. A RAFT-style fine-tune of a 0.6–1.7B model on teacher answers (grounding/citation/refusal, not knowledge injection) is the registered follow-up experiment; KV-cache precompute (C6) is explicitly deferred with the storage arithmetic recorded.
- **Changes:** clarifies PRD non-goal "Không fine-tune LLM" as "no fine-tuning for knowledge injection"; fine-tuning for grounded answering is allowed if it passes the gate.
- **Gate:** tokens/s and TTFT on the target CPU at 1/8/32 concurrent users; identical outputs with speculation on/off at temperature 0; citation validity 100%; faithfulness not lower than base.

---

## 5. Cheap-test plan (ordered, all on the M1 eval set + target CPU)

| # | Test | Needs | Effort |
|---|---|---|---|
| 1 | `dev-unaccented` / `dev-typo` robustness of BM25, dense, hybrid; with stripped field | M1 `dev`, BM25 index | ½ day |
| 2 | RRF vs linear α fusion; syllable vs word-segmented BM25 | same | ½ day |
| 3 | Near-dup rate (MinHash) on the corpus sample; duplicates in top-20 | corpus sample | ½ day |
| 4 | Off-the-shelf Vietnamese extractive QA on top-1/top-3 passages (lookup + unanswerable slices) | M1 pipeline | 1 day |
| 5 | n-gram speculative decoding on/off; grammar citations on/off (M3 generator) | target CPU | 1 day |
| 6 | 200-doc synthetic-query pilot → doc2query-- field + 1-epoch embedder fine-tune | generator access | 2–3 days |
| 7 | Teacher→student reranker distillation on pilot queries | #6 | 2–3 days |
| 8 | Cache precision vs hit-rate with paraphrase + hard-negative pairs | `dev` | 1 day |
| 9 | QA-bank coverage/precision curve on real `dev` questions | #6 | 1 day |
| 10 | Evidence-sentence prompt vs full chunks: faithfulness + TTFT | #4 or reranker sentence scores | 1 day |

---

## 6. Gaps and cautions

- **No Vietnamese PDF QA benchmark exists**; nearly every number above is English or MS MARCO. The only Vietnamese multi-domain retrieval study found (EACL 2026 Findings) subsampled datasets to 1,000 pairs and evaluated neural retrievers zero-shot.
- **Unknowns that change the ranking:** share of unaccented queries (B1), query repetition rate (E1/E3/A3), document types and table share (A4, Q4), whether ingest may use external/GPU models (A1, C5; Q5).
- **Vietnamese small-LLM evidence is thin.** Vi-Qwen2-7B-RAG's card reports VMLU 56.04 but no numeric RAG score ([model card](https://featherless.ai/models/AITeamVN/Vi-Qwen2-7B-RAG/readme)); no public scores for the 1.5B/3B RAG variants (R03). Vistral/SeaLLM/Qwen3 small-size Vietnamese RAG comparisons: none found. The M3 bake-off must decide on `dev`.
- **Licences to check before use:** jina-colbert-v2 (non-commercial), ViRanker (licence not stated in paper), MinerU and ColEmbed (flagged in R02).
- **Numbers computed by me** (FLOPs ratios, KV-cache sizes, ingest generation time) are order-of-magnitude estimates from public model configs and R03's own throughput figures; verify on the target hardware.

## Sources

- GPL — https://arxiv.org/abs/2112.07577v3
- Doc2Query-- (ECIR 2023) — https://arxiv.org/abs/2301.03266v3
- PAQ / RePAQ (TACL 2021) — https://arxiv.org/abs/2102.07033v1
- TableRAG (NeurIPS 2024) — https://arxiv.org/abs/2410.04739v3
- Which Works Best for Vietnamese? (EACL 2026 Findings) — https://aclanthology.org/2026.findings-eacl.110v2.pdf
- Multi-stage IR for Vietnamese legal texts — https://arxiv.org/pdf/2209.14494v2.pdf
- Discourse: diacritics in Vietnamese search — https://meta.discourse.org/t/do-not-strip-diacritics-for-search-in-vietnamese/96050
- ViRanker — https://arxiv.org/pdf/2509.09131
- mMARCO multilingual MiniLM cross-encoder — https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1
- BGE-M3 — https://arxiv.org/html/2402.03216v4
- Token pooling — https://arxiv.org/abs/2409.14683
- MUVERA — https://research.google/blog/muvera-making-multi-vector-retrieval-as-fast-as-single-vector-search/
- Jina-ColBERT-v2 — https://arxiv.org/html/2408.16672v3
- OpenSearch multilingual inference-free sparse model — https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-multilingual-v1
- Seismic (SIGIR 2024) — https://arxiv.org/abs/2404.18812v1
- Embedding quantization — https://huggingface.co/blog/embedding-quantization
- Static embeddings — https://huggingface.co/blog/static-embeddings
- Query encoder distillation (SustaiNLP 2023) — https://arxiv.org/abs/2306.11550v1
- Provence — https://huggingface.co/blog/nadiinchi/provence
- VLSP 2021 ViMRC — https://arxiv.org/html/2203.11400v3
- LLMA, Inference with Reference — https://arxiv.org/abs/2304.04487
- Prompt lookup decoding — https://www.github.com/apoorvumang/prompt-lookup-decoding
- Compression Is Not Evaluation-Neutral — https://arxiv.org/pdf/2606.21807
- RAFT — https://arxiv.org/html/2403.10131v2
- Block-Attention (ICLR 2025) — https://arxiv.org/html/2409.15355v5
- Synthetic continued pretraining / EntiGraph (ICLR 2025) — https://arxiv.org/html/2409.07431v2
- Generative retrieval at scale (EMNLP 2023) — https://arxiv.org/abs/2305.11841
- vCache (ICLR 2026) — https://arxiv.org/html/2502.03771v5
- Vi-Qwen2-7B-RAG model card — https://featherless.ai/models/AITeamVN/Vi-Qwen2-7B-RAG/readme
- Repo inputs: `docs/research/01..03`, `docs/02-ARCHITECTURE.md`, `docs/adr/ADR-001..004`, `STATUS.md` §3.
