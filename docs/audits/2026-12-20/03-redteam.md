> **Báo cáo gốc của subagent (tiếng Anh), audit ngày `2026-12-20`.** Giữ nguyên làm bằng chứng; số dòng (file:line) trỏ vào phiên bản tài liệu **trước** khi sửa (commit `1783622`). Bản tổng hợp tiếng Việt: [../2026-12-20-AUDIT-REPORT.md](../2026-12-20-AUDIT-REPORT.md).

# 03 — Red-team review: CPU-only, sub-second Vietnamese document QA (`doc-understanding`)

- **Reviewer stance:** skeptical senior search / LLM-infrastructure engineer
- **Date:** 2026-12-20
- **Scope:** `docs/02-ARCHITECTURE.md`, `docs/adr/ADR-001..004`, `docs/01-PRD-AND-SCOPE.md`, `docs/03-EVALUATION-AND-BENCHMARKS.md`, `docs/research/03-CPU-SUB-SECOND-ARCHITECTURE.md` (R03). The repo was only read, never edited.
- **Scratch experiments:** scripts and `*.jsonl` results were kept in the audit session scratch folder and are not committed to this repo.
- **Hardware for every measurement below:** a KVM guest with 4 vCPU of Intel Xeon @ 2.10 GHz (family 6, model 207), AVX-512 VNNI, AMX-BF16/INT8, 1 thread per core as reported by the guest, 15 GB RAM. Software: Python 3.13, ONNX Runtime 1.32, OpenVINO 2026.5.1, Tantivy (tantivy-py 0.27), faiss-cpu 1.16.1.
- **Caveat that applies to every speed number here:** Hugging Face and download.pytorch.org are blocked from this sandbox, so **all models have random weights** with the real architecture. The numbers are valid for speed only, never for quality. The text corpora are synthetic Zipf "syllable" streams, so the BM25 numbers measure scaling and cost, not relevance.

---

## 0. Verdict in one paragraph

The *shape* of the design is right: two beats, heavy work at ingest, rules before routers, local retrieval. The *numbers* are not, and the errors all point the same way. Milestone A at ~300–350 ms p95 is achievable at the **small** tier, and at the medium tier only with ~2× the cores the docs assume. At the **large** tier, as specified (global BM25 over syllable unigrams + bigrams, post-filter ACL, 32–64 shards with no tail tolerance), it is **not achievable**. Two items are correctness/security bugs, not performance bugs: **ACL post-filtering** and the **semantic cache keyed without permissions**. The LLM part is consistently under-costed, because Vietnamese prompts are 1.5–3× longer in tokens than the "600–800 tokens" assumed and the sufficient-context check sits on the critical path. At the medium and large tiers, "CPU only" for generation is roughly **5–15× more expensive than a few small GPUs** (estimate below). Unless Q5 says the CPU constraint is regulatory, the framing should change to "CPU-first retrieval; generation on whatever is cheapest".

---

## 1. Issue register

Severity: **Critical** = wrong answers, data leaks, or a tier that cannot meet its target as designed. **Major** = numbers off by ≥ 1.5× or a missing mechanism that will bite in production. **Minor** = imprecision or a doc inconsistency.

| # | Sev | Area | One line |
|---|---|---|---|
| C1 | Critical | Permissions | "RRF + lọc quyền 5 ms" is post-filtering. Users with narrow access get empty or wrong top-k, and filtered ANN has very different latency. |
| C2 | Critical | Cache | The semantic answer cache and the precomputed QA pairs are not keyed by permission scope or corpus version, so they leak across users and serve stale answers. |
| C3 | Critical | BM25 at scale | Syllable unigrams make every query's cost linear in corpus size. Measured 32–36 ms per 1M chunks single-thread → ~16–18 core-s per query at 500M chunks. The 20 ms budget and the vCPU table are off by an order of magnitude at the large tier. |
| C4 | Critical | Ingest | OCR/VLM parsing and LLM-generated QA pairs on CPU at the large tier is centuries of core-time. Neither is costed. |
| M1 | Major | Rerank | 150–250 ms p95 for 30 passages needs ~30 cores *in flight per query* plus per-passage parallelism. Recomputed pool sizes are 1.5–2× the doc's. The "self-measured 650 ms is pessimistic" claim is wrong for int8 VNNI. |
| M2 | Major | Rerank quality | 192-token truncation discards ~30–50% of a 200–300-word Vietnamese chunk. |
| M3 | Major | Fan-out tail | With 32–64 shards, a 0.2–1% per-shard stall rate turns a 20 ms BM25 stage into 64–151 ms p95. No hedging or deadline in the design. |
| M4 | Major | Latency budget | The doc sums per-stage p95s and omits network hops, passage fetch, the batching window, queueing, and diacritic-less query handling. |
| M5 | Major | Vector index | Binary quantisation of anisotropic (e5/bge-style) embeddings loses recall unless centred/rotated. Rescoring from SSD via mmap is serial page faults, and network block storage cannot supply the IOPS. RAM sizing omits BM25, stored text, ACL metadata and replicas (~10× understated). |
| M6 | Major | Two-beat UX | Beat 1 "highlights the answer", an extractive-QA claim with no calibrated confidence. Beat 2 can contradict it. The router is trained on reranker scores that are uncalibrated across query types, with no traffic to train on at launch. |
| M7 | Major | LLM sizing | Prompts are ~1.1–2.4k Qwen tokens, not 600–800. The sufficient-context check (0.5–2 s) is not in the milestone-B budget. LLM vCPU is under-estimated ~1.5–3×. 1.7B is likely too weak for faithful Vietnamese answers. |
| M8 | Major | Framing / cost | CPU-only generation costs ~5–15× a small-GPU deployment at medium and large tiers. |
| M9 | Major | Vietnamese input | No handling of queries typed **without diacritics** (very common), which syllable BM25 with diacritics will miss entirely. |
| M10 | Major | Evaluation | Latency tests at 1/8/32 closed-loop users cannot validate 50/500 QPS. Open-loop load, a full-size corpus, cold cache, ingest-during-query and shard failure are all missing. 100–200 questions are too few to evaluate a router per question type. |
| M11 | Major | Cache hit rate | The 30% cache hit rate is unsupported for enterprise document QA. The cited 56% comes from a Chatbot Arena replay. |
| M12 | Major | vCPU ≠ core | Cloud "vCPU" is a hyperthread. AMX/VNNI throughput is per physical core, so matrix-bound stages may need up to 2× the vCPU the tables show. |
| M13 | Major | Security | Indirect prompt injection via uploaded PDFs, parser sandboxing, deletion propagation (index, cache, QA pairs, logs), tenant noisy-neighbour. Not addressed. |
| m1 | Minor | Docs | Milestone A is "300–350" in docs/02 and ADR-002 but "300–400" in R03. |
| m2 | Minor | Docs | "LambdaMART saves ~60% of rerank" compares 50→20 passages, but the budget already assumes 20–30. Against the budget the saving is ~0–33%. |
| m3 | Minor | Docs | The R03 hardware is called "Sapphire Rapids"; the guest reports model 207, which is the Emerald Rapids generation. This doesn't matter for conclusions, but the Hardware Profile rule in docs/03 requires exactness. |
| m4 | Minor | Index | HNSW deletes are tombstones: recall decays with churn, and periodic rebuild/compaction is needed and should be costed. |

---

## 2. Latency budget (task item 1)

### 2.1 Reranker: what 150–250 ms for 20–30 passages really costs (M1)

**Measurement 1. ONNX Runtime int8, fused graph.** A random-weight XLM-R-base-shaped encoder (12 × 768, FFN 3072) was built with ORT's fused contrib ops (`Attention`, `SkipLayerNormalization`, `BiasGelu`), which is the graph ORT's transformer optimiser produces, then dynamically quantised (QAttention + MatMulInteger). Scripts: `build_encoder.py`, `bench_encoder.py`; results in `bench_base_int8.jsonl`.

| Shape (passages × tokens) | 1 thread p50 | 4 threads p50 / p95 | core-ms per 1k tokens |
|---|---|---|---|
| 20 × 256 | 3 249 ms | 904 / 1 036 ms | 635–707 |
| 30 × 224 | 4 014 ms | 1 031 / 1 165 ms | 597–614 |
| 30 × 160 | 2 586 ms | 657 / 689 ms | 539–548 |

The XLM-R-base encoder costs ≈ 170 MFLOP per token, so 0.6 core-s per 1k tokens ≈ 280 GOPS per core. That is **~50% of the AVX-512-VNNI int8 peak** (2 ports × 64 MAC × 2.1 GHz ≈ 540 GOPS). R03 says its unfused 653 ms (20 × 256, 4 vCPU) is "pessimistic" and an optimised runtime "will be faster". **For int8 on VNNI that is false.** The fused graph measured 904 ms on the same shape on this guest. There is little headroom left on VNNI.

**Measurement 2. OpenVINO bf16 (AMX) vs f32.** Same architecture, built natively in OpenVINO. Script `ov_encoder.py`; results in `bench_ov_base.jsonl`.

| Shape | f32 1 thread | bf16 1 thread | bf16 4 threads p50 / p95 |
|---|---|---|---|
| 20 × 256 | 1 442 core-ms/1k tok | **358 core-ms/1k tok** | 865 / 950 ms |
| 30 × 224 | 1 405 | **432** | 1 075 / 1 229 ms |

AMX bf16 is ~1.4–1.7× more efficient per core than VNNI int8. That is the only real "faster runtime" lever, but one *session* with 4 threads scales poorly: ~1.9× from 1→4 threads.

**Measurement 3. Data-parallel scoring.** Each worker is one single-thread process scoring 2 passages × 224 tokens in bf16; 1, 2 and 4 workers ran concurrently. Script `ov_parallel.py`; results in `bench_ov_parallel.jsonl`.

| Concurrent workers | p50 | p95 | p99 |
|---|---|---|---|
| 1 | 158 ms | 263 ms | 296 ms |
| 4 | 170 ms | 322 ms | 328 ms |

Throughput scales close to linearly, but the per-task tail is wide: p95 ≈ 1.7–1.9 × p50 on this VM.

> **Pitfall found while measuring:** OpenVINO's default `ENABLE_CPU_PINNING=True` pins every single-thread process to the **same core**. The first run showed perfectly linear slow-down (2 procs → 2×, 4 → 4×). Any multi-process deployment of OpenVINO (or llama.cpp with `--cpu-mask` defaults) must set pinning explicitly per worker. Add this to the benchmark rules in docs/03.

**What this implies.** A query reranking 30 × 224 tokens costs **≈ 2.4–2.9 core-s (bf16 AMX)** or **≈ 3.6–4.1 core-s (int8 VNNI)**. Reaching 150–250 ms means splitting the passages across ~15–30 cores at once. The latency is then the **max over 15–30 tasks**, not the mean.

**Simulation** (`sim_rerank_pool.py`, `sim_rerank_pool.jsonl`): a shared pool of single-thread workers; each query is 30 one-passage tasks with lognormal service time (median 80 ms, σ = 0.31, taken from the measured spread); Poisson arrivals.

| Tier (QPS) | Cores in pool | Utilisation | Rerank p50 / p95 / p99 |
|---|---|---|---|
| 5 | 16 | 0.79 | 418 / **1 275** / 1 881 ms |
| 5 | 32 | 0.39 | 168 / 288 / 373 ms |
| 5 | 48 | 0.26 | 156 / **220** / 263 ms |
| 50 | 160 | 0.79 | 163 / 255 / 313 ms |
| 50 | 240 | 0.52 | 149 / **199** / 231 ms |
| 500 | 1 600 | 0.79 | 149 / 198 / 230 ms |
| 500 | 2 400 | 0.52 | 149 / **198** / 230 ms |

Conclusions:

- The "≥ 16 cores" in docs/02 is the wrong *kind* of number. A single 16-core box at the small tier gives **p95 ≈ 1.3 s**, because 5 QPS × 0.2 s already means one query in flight on average, and bursts queue. You need **~48 cores at the small tier** for p95 ≈ 220 ms, **~240 at medium** and **~2 400 at large**, for reranking alone, on AMX bf16. Multiply by ~1.5 on VNNI int8 (no AMX, e.g. AMD Zen 4 without AMX) and by up to 2 if the "vCPUs" are hyperthreads (M12).
- Even with unlimited cores the floor is ~150 ms p50 / ~200 ms p95, because it is the max of 30 noisy tasks. The budget's 150 ms lower bound is the realistic *median*, not the p95.
- **Fixes**, in order of payoff:
  1. Rerank **10–15** passages, not 20–30, after a cheap first-stage reorder. LambdaMART is fine, but it needs labels; until then use a learned-weight fusion.
  2. **Distil a small reranker** (e5-small-sized, 12 × 384 ≈ ¼ of the FLOPs) on your own traffic, with the large reranker as teacher. This is the single biggest lever and is already listed as "if still too slow". Make it the plan, not the fallback.
  3. Use **AMX bf16** hardware only (Sapphire/Emerald/Granite Rapids) and dedicated rerank workers with explicit core masks.
  4. **Hedge** the slowest passage task: re-issue at the 90th percentile and take whichever finishes first.
  5. Consider **late interaction** (ColBERT-style) so documents are pre-encoded at ingest and query-time cost is MaxSim only. R03 already cites LIRK-Bench (MaxSim ≈ 0.4% of time). This moves ~90% of rerank FLOPs to ingest, which is exactly ADR-002's philosophy.

### 2.2 Fan-out tail across shards (M3)

`sim_fanout.py` and `sim_fanout.jsonl`: per-shard BM25 latency is lognormal with median 10 ms and σ = 0.45 (p95 ≈ 21 ms, i.e. meeting the 20 ms budget *per shard*), plus a rare "stall" (GC pause, page-cache miss, noisy neighbour) of 30–150 ms with probability `p`.

| Shards | p_stall = 0 | p_stall = 0.2% | p_stall = 1% |
|---|---|---|---|
| 1 | p95 20.9 ms | 21.1 | 22.0 |
| 16 | 34.0 | 39.1 | **123.0** |
| 32 | 37.6 | 64.2 | **141.9** |
| 64 | 41.5 | 112.6 | **151.4** |

With no stalls at all, fan-out to 32 shards already doubles p95, because the p95 of the max is the per-shard p99.8. With realistic JVM (OpenSearch) or page-cache stalls, the BM25 stage alone exceeds the whole 20 ms + 20 ms + 5 ms retrieval budget. Reference: Dean & Barroso, *The Tail at Scale*, CACM 2013 (https://research.google/pubs/pub40801/).

**Fixes:** per-shard **deadline** with partial results (drop a late shard; log it); **hedged requests** to a replica after the shard's p95; **fewer, bigger shards** with intra-shard parallelism (Vespa/Lucene segment-parallel search); a Rust/C++ engine or tuned G1/ZGC if JVM; pin shard processes; keep postings in RAM (see §3.3).

### 2.3 End-to-end Milestone A (M4)

The doc adds stage p95s (≈ 300 ms) and omits several stages. The same simulation, now **with** the omitted stages (4 internal network hops at 0.5 / 2 ms p50 / p95 each, a 0–7.5 ms batching window, passage-text fetch for 30 chunks, and highlight), gives:

| Shards | Sum of stage p95s | True e2e p50 | **True e2e p95** | e2e p99 |
|---|---|---|---|---|
| 1 | 316 ms | 213 ms | **268 ms** | 296 ms |
| 32 | 371 ms | 236 ms | **307 ms** | 359 ms |

This assumes **no queueing anywhere**, the rerank pool sized as in §2.1, and only a 0.2% stall rate. So ~300–350 ms is achievable with ~2× the doc's cores at small and medium. At large it holds only if C3 (BM25 cost) is fixed. Otherwise BM25 alone is hundreds of ms per shard. Also missing from the budget:

- **Permission resolution** (user → groups → allowed docs) on a cold identity cache: an extra service hop, 5–30 ms p95.
- **Diacritic restoration / dual-field query** for Vietnamese (M9): ~0–20 ms depending on approach.
- **Dynamic batching** at the small tier: at 5 QPS a 5–10 ms window almost never fills, so it is pure added latency. Use "batch what is already queued, never wait" (adaptive batching) instead of a fixed window.
- **Cold caches after deploy or autoscale:** the first minutes after a node joins run from disk. Use warm-up traffic replay before taking load, and put it in the deploy runbook.

### 2.4 Recomputed vCPU for search + rerank (Milestone A, no cache discount, 50% target utilisation as in R03)

Per-query core-seconds, from the measurements above:

| Component | Small (500k) | Medium (50M) | Large (500M) | Basis |
|---|---|---|---|---|
| Query encode (bge-m3 int8) | 0.1 | 0.1 | 0.1 | R03 24 ms × 4 threads |
| BM25 uni + bi as designed | 0.02 | 1.6–1.8 | **16–18** | measured 32–36 ms / 1M chunks, linear (§3.3) |
| BM25 with common unigrams pruned | 0.005 | 0.5 | 5 | measured ~10 ms / 1M chunks |
| ANN + rescoring (all shards) | <0.01 | 0.05 | 0.2 | ~3 ms × shards |
| Rerank 30 × 224 (bf16 AMX) | 2.4–2.9 | 2.4–2.9 | 2.4–2.9 | §2.1 |
| Merge, fetch, highlight | 0.05 | 0.05 | 0.1 | estimate |
| **Total, as designed** | **~2.6–3.1** | **~4.2–5.0** | **~19–21** | |
| **Total, with pruned BM25** | ~2.6–3.1 | ~3.1–3.6 | ~7.8–8.3 | |

| Tier | Doc's vCPU | Recomputed, as designed | Recomputed, pruned BM25 | Notes |
|---|---|---|---|---|
| Small, 5 QPS | ~24 | **~48–64** (latency-bound, not throughput-bound; see §2.1 sim) | same | ×1.5 if no AMX |
| Medium, 50 QPS | ~230 | **~420–500** | ~310–360 | ×1.5 if no AMX; up to ×2 if vCPU = hyperthread |
| Large, 500 QPS | ~2 300 | **~19 000–21 000** | **~7 800–8 300** | Only collection scoping (C3 fix) brings this back to the ~3 000 range |

---

## 3. Index sizing (task item 2)

### 3.1 Binary quantisation recall (M5)

Synthetic mechanism test (`binary_recall.py`, v2 in `binary_recall_v2.jsonl`): 200k × 1024-d vectors with low intrinsic rank (48) plus noise, then a shared mean direction added to mimic the "all cosines ≈ 0.7–0.9" anisotropy of e5/bge-family models. Exact flat Hamming search (no HNSW), then exact rescoring of the top `cand` candidates.

| Median cosine of random pairs | Recall@10, rescore 40, raw sign | Rescore 200, raw | Rescore 40, **mean-centred** | Rescore 200, mean-centred |
|---|---|---|---|---|
| 0.0 (isotropic) | 0.895 | 0.996 | 0.894 | 0.996 |
| 0.5 | 0.770 | 0.963 | 0.885 | 0.995 |
| **0.8 (e5-like)** | **0.584** | **0.857** | 0.885 | **0.996** |

This is synthetic data and only shows the mechanism: sign-binarisation without centring wastes bits on the shared mean direction. Qdrant's own guidance says binary quantisation works well only for some models and high dimensions (R03 already notes "chỉ đạt recall khi các chiều không lệch dấu nhiều"). HNSW navigation on Hamming distance (1 024 possible integer distances, many ties) loses more on top of this.

**Fixes:**

- Mean-centre, or better, apply a random rotation or ITQ / RaBitQ-style quantisation before taking signs.
- Prefer **HNSW on int8 (or 4-bit PQ) with binary only for an oversampled first pass**.
- Oversample ≥ 4–10× before rescoring.
- Make "recall@10 vs exact float search on 10k real queries" a hard M1 gate per embedding model (bge-m3 vs multilingual-e5-large-instruct behave differently).

### 3.2 RAM, SSD IOPS, build and update cost (M5, m4)

**RAM is understated ~10×.** R03's "≈ 130 GB at 500M" counts only binary vectors + HNSW. A realistic per-replica total at 500M chunks:

| Item | Size |
|---|---|
| Binary vectors | 64 GB |
| HNSW graph (M = 16, layer 0 = 32 links × 4 B plus upper layers) | ~70 GB |
| int8 vectors | 512 GB (RAM or NVMe) |
| BM25 postings, no positions (measured 806 B/chunk, §3.3) | ~400 GB; positions for highlighting/phrases ≈ ×2 |
| Stored chunk text for reranking and highlighting (~1.5 KB raw, ~0.6 KB compressed) | ~300 GB |
| ACL / doc metadata (~50 B/chunk) | ~25 GB |
| **Total per replica** | **~1.4–1.8 TB**; ×2–3 replicas for 500 QPS and HA |

That is fine to buy, but it is a different machine count and cost than "130 GB".

**SSD rescoring:**

- 500 QPS × 200 candidates = 100k random reads/s *if rescoring is global*. If each of 32 shards rescores its own top-200, it is **3.2M reads/s** cluster-wide (~100k/s per shard primary). Each 1 KB vector costs a 4 KB page, so read amplification is 4×.
- Local NVMe handles this. **Network block storage cannot**: EBS gp3 baseline is 3 000 IOPS.
- Latency: if rescoring goes through **mmap page faults** (the Qdrant/usearch default on-disk mode), the 200 reads are effectively **serial**: 200 × ~80–100 µs ≈ 16–20 ms per shard, which consumes the whole vector budget.

**Fixes:** keep int8 **in RAM** (≈ 16 GB per shard at 32 shards; cheaper than the engineering), or cut dimensions (MRL/PCA to 512 halves it); if on disk, use io_uring / async batched reads and local NVMe instance storage only.

**Build cost** (minor): R03 measured usearch 300k vectors in 87 s on 4 vCPU ≈ 1.16 core-ms per vector. With a log-N factor (~1.6×) at 500M that is ≈ **0.9 M core-s ≈ 260 core-hours per replica**. That is acceptable.

**Update and delete:**

- Tombstones degrade recall over time. Schedule segment rebuilds and cost them.
- **ACL changes are the expensive update.** A folder permission change can touch millions of chunks. Store ACLs at the document or group level and resolve them at query time; never denormalise user lists onto chunks.
- **Re-embedding the whole corpus on a model change** is ~175B tokens. bge-m3-size on AMX bf16 ≈ 1.3–1.5 core-s per 1k tokens (scaled ×3.55 by FLOPs from the measured base) → **~68k core-hours (~8 core-years)**. On GPUs it is days. Keep the "GPU for batch embedding" option explicit, and version the index by model.

### 3.3 BM25 on syllables + bigrams at 500M (C3)

**Measurement.** Tantivy, synthetic Vietnamese-like corpus: 7 000 "syllables", Zipf exponent 1.05, 250 syllables per chunk, two fields (unigrams, adjacent bigrams), frequencies only, top-100, single-thread searcher, 120 queries. Scripts `bm25_tantivy.py` and `bm25_query_variants.py`; results in `bm25_1M.json` and `bm25_variants_1M.jsonl`.

| Chunks | Query (syllables) | p50 | p95 |
|---|---|---|---|
| 100k | 15 | 5.4 ms | 6.9 ms |
| 1M | 6 | 23.5 ms | 34.0 ms |
| 1M | 15 | 36.4 ms | 50.8 ms |
| 1M | 25 | 46.0 ms | 65.5 ms |

The 15-syllable query cost **6.7× for 10× the data**, which is near-linear. Index size: **806 B/chunk** (no positions, no stored text), built at ~5.5k chunks/s on 4 vCPU.

**Why it is linear:** Vietnamese has only ~6–7k syllables. The top few hundred ("của", "và", "các", "được", "trong", "có", "là", "người"…) occur in nearly every chunk, so their posting lists are ~N long, and many of their bigrams are too. A 15-syllable question becomes 29 terms, several of which are almost stop-words. Block-max WAND cannot skip much when many terms have similar low IDF.

**Query variants on the 1M index:**

| Query form | p50 | p95 |
|---|---|---|
| Unigrams + bigrams (doc design) | 32.4 ms | 40.9 ms |
| Unigrams only | 26.9 ms | 32.5 ms |
| Bigrams only | 9.7 ms | 16.7 ms |
| Bigrams + unigrams outside the top-300 syllables | 10.9 ms | 17.2 ms |

**Extrapolation (linear, same engine):**

- 50M chunks ≈ 1.6–1.8 core-s per query as designed (≈ 0.5 pruned). With 16 shards of ~3M chunks, ~100 ms per shard as designed vs the 20 ms budget.
- **500M chunks ≈ 16–18 core-s per query as designed** (≈ 5 pruned). At 500 QPS that is **8 000–9 000 busy cores for BM25 alone** (≈ 2 500 pruned), against a doc total of 2 300 for *all* of search + rerank.
- Lucene may be ~1.5–2× faster than tantivy-py here (Python call overhead is negligible at these times). That does not change the order of magnitude.
- Synthetic i.i.d. text over-states bigram document frequency somewhat. Real Vietnamese has strongly skewed common bigrams ("của các", "theo quy định"…), so the conclusion holds. **Re-measure on the real corpus at M1.**

**Fixes, combined:**

1. **Scope every query to a collection / tenant / permission partition.** This is the dominant real-world lever. Enterprise users rarely need all 500M chunks, and index partitioning also solves C1.
2. At query time drop unigrams with df > ~1–5% (keep them inside bigrams) and cap terms. This gave **3×** in the measurement.
3. Use static index pruning / impact-ordered postings with early termination (anytime ranking).
4. Evaluate whether BM25 is needed at all at the large tier versus bge-m3's learned sparse output with pruning, or a tiered "head" index.
5. Budget BM25 as **~10–35 core-ms per 1M chunks searched**, not as a constant 20 ms.

---

## 4. Two-beat response and the "needs LLM?" router (task item 3) — M6

**Failure modes:**

1. **Confidently wrong beat 1.** Milestone A "highlights the answer" from the top-1 passage. That is extractive QA with precision@1 equal to nDCG@1 of the reranker, typically 50–75% on hard sets, with no abstention. Users anchor on the first thing they see and often leave before beat 2.
2. **Beat 1 and beat 2 contradict each other.** The LLM uses passages 1–5 and may answer from passage 3, or refuse, while beat 1 has already bolded a sentence in passage 1. The UI has no reconciliation rule.
3. **The router cuts synthesis questions.** The features (reranker score, top-1/top-2 gap, question type) measure *retrieval confidence*, not *answer completeness*. A comparison or aggregation question ("so sánh…", "tổng hợp các trường hợp…") can have a very confident top-1 passage that holds only half the answer. Cross-encoder scores are also not calibrated across query lengths or types.
4. **Cold start.** LightGBM needs labelled traffic that does not exist before launch, and 100–200 eval questions give ~20–30 per type. A 95% CI on a per-type false-stop rate is then about ±15–20 points.
5. **Distribution shift:** new document types or new question styles silently change the router's error rate.

**Design changes:**

- Present beat 1 as **evidence** ("Nguồn liên quan nhất"), not as "the answer". Bold a span **only** when a calibrated extractive model or the reranker plus span score clears a threshold chosen for ≥ 90–95% precision on dev. Otherwise show the passage with query terms highlighted only.
- **Reconcile:** when beat 2 cites a different passage than beat 1, or abstains, beat 2 visibly replaces beat 1's highlight with a short note. Log every disagreement as an eval signal.
- Train the router as **cost-sensitive classification** with an asymmetric loss (a wrongly stopped synthesis question costs more than an unnecessary LLM call). Add lexical cue features (comparison, enumeration, "vì sao", "bao nhiêu… tất cả"), the number of distinct documents in the top-5, and the score mass spread across passages.
- Start with a **rule** (always call the LLM except for a whitelist of lookup patterns with a high top-1 margin) and an **"Expand answer" button**, which also produces free labels.
- **Eval metrics to add to docs/03:** beat-1 span precision; beat-1/beat-2 contradiction rate; router false-stop rate **per question type**, with CIs; and user-level "expanded after beat 1" rate as an online proxy. Size the eval set so the synthesis and multi-hop types have ≥ 100 questions each before the router is allowed to stop anything; synthetic questions generated at ingest can pad the dev set but never held-out.

---

## 5. Semantic answer cache and precomputed QA pairs (task item 4) — C2, M11

### 5.1 Permission leakage (Critical)

An answer generated from documents user A may read, cached under the query embedding, is served to user B who lacks access. This is a straightforward data leak. The same applies to precomputed QA pairs generated from a restricted section.

**Fix:**

- Cache key = (tenant, **permission-scope hash** of the user's effective groups, normalised query, corpus/collection **version vector**).
- On every hit, **re-verify** that every cited chunk is readable by the requester and still at the cited version.
- Precomputed QA pairs carry the source document's ACL and are filtered like chunks.
- Never share cache entries across tenants.

### 5.2 Staleness

Invalidating "entries that cite a changed document" is not enough. A *new* or *updated* document can make a cached answer wrong without having been cited ("mức phạt mới nhất là bao nhiêu?").

**Fix:**

- Bump a per-collection version on any ingest and treat entries from older versions as stale; or, on a hit, re-run the (cheap) retrieval and serve the cached answer only if the top-k document set is unchanged.
- Add a TTL.
- **Deletion must purge** cache entries, QA pairs and KV caches (M13).

### 5.3 Wrong-hit risk with Vietnamese paraphrase

A cosine threshold of ≈ 0.95 treats "thuế suất năm 2023" and "thuế suất năm 2024", or "Điều 5" and "Điều 15", as near-identical. Embeddings are weak on numbers, dates, negation ("được" vs "không được") and entity swaps. vCache (ICLR 2026; https://arxiv.org/abs/2502.03771v4) shows static similarity thresholds give uncontrolled error rates and proposes per-entry verified thresholds.

**Fix:**

- Require an **exact match on extracted "slots"** (numbers, dates, article/clause ids, named entities, negation) in addition to embedding similarity.
- Prefer exact-match on the normalised query (NFC, tone-mark placement, lower-case, punctuation) as the main cache.
- Use semantic hits only above a per-entry calibrated threshold, and measure the **false-hit rate** on a labelled paraphrase set, not only the hit rate.

### 5.4 The 30% hit-rate assumption (M11)

The cited 56% is an AWS replay of Chatbot Arena prompts, a corpus with many duplicates and short generic prompts. Enterprise document QA has long, specific, entity-laden questions, so the hit rate is unknown and could be 5–15%. **Size LLM capacity at 0–10% hit rate** and treat the cache as upside. Measure the real rate in a shadow week before relying on it (R03 step 6 says this; the vCPU tables should not bake in 30%).

### 5.5 Precomputed QA pairs cost and quality

At the large tier, 10M documents × ~10 sections = ~100M generation calls of ~1.5k input + ~400 output tokens. On CPU with 1.7B that is ≈ 30 core-s per call → **~3 × 10⁹ core-s ≈ 95 core-years**; at medium ≈ 9.5 core-years.

Quality risk: 1.7B models writing Vietnamese answers that are then served *without* an LLM in the loop is the least-verified path in the system.

**Fix:** generate QA pairs only for high-traffic collections (driven by logs), on GPU/API in batch if Q5 allows, with an automatic faithfulness check; store them with version and ACL.

---

## 6. LLM on CPU (task item 5) — M7, M8

### 6.1 Prompt length is underestimated

Three to five chunks of 200–300 words is 600–1 500 Vietnamese syllables. Qwen-family byte-level BPE typically spends more than one token per Vietnamese syllable (diacritics). Assuming 1.2–1.8 tokens per syllable, the prompt is **~1.1–2.4k tokens** with the system prompt and question, not 600–800. (I could not run the Qwen tokenizer here because HF is blocked. **Measure it on 1 000 real chunks at M1**.)

Prefill time and cost scale linearly, so milestone B and LLM vCPU are both **1.5–3× worse** than stated. The same problem hits the reranker (M2): XLM-R needs ~1.1–1.4 tokens per syllable, so a 250-syllable chunk is ~275–350 tokens, and **192-token truncation drops ~30–45%** of the chunk, possibly the answer. **Fix:** chunk to ≤ 180 *model tokens* (measured), or rerank with max-over-windows (costs more), or rely on late interaction.

### 6.2 Sufficient-context check on the critical path

R03 costs the check at 0.5–2 s on 4 vCPU and ADR-003 puts it on the LLM path, but milestone B (< 1 s TTFT) does not include it. **Fix:** run it *in parallel* with generation and suppress or replace the answer if it fails, or fold it into the generation prompt ("trả lời 'không tìm thấy' nếu…") and verify after the fact with citation checking.

### 6.3 Recomputed per-call cost

Derived from R03's own self-measured 228–256 tok/s prefill for 1.7B on 4 vCPU, consistent with SGLang's 268 ms for 1 024 tokens on a 3B model across 128 cores.

| Model | Prefill 1.8k tokens | Decode 150 tokens (batched) | Total per call |
|---|---|---|---|
| Qwen3-1.7B Q4_0 | ≈ 28 core-s | ≈ 3 core-s | **≈ 20–40 core-s** over the 1.1–2.4k range |
| Qwen3-4B | ×~2.3 | | **≈ 45–90 core-s** |

The doc's 10–25 core-s figure fits only the 800-token, 1.7B case.

### 6.4 Concurrency, NUMA and KV cache

- **KV cache is not the constraint.** Qwen3-1.7B: 28 layers × 8 KV heads × 128 × 2 (K, V) × 2 B ≈ 112 KB/token; 4B (36 layers) ≈ 147 KB/token. 32 streams × 2k tokens ≈ 7–9 GB. Fine.
- **The constraint is prefill compute and head-of-line blocking.** In llama.cpp-style servers, a new 2k-token prefill stalls the decode steps of every active stream on that instance. Under Poisson arrivals, TTFT p95 < 1 s needs each socket at ≤ ~50% prefill utilisation. On a 64-core AMX socket, prefilling 1.8k tokens with 1.7B takes ≈ 0.45–0.6 s, so **≈ 1 LLM call/s per socket** for the TTFT target. Milestone B < 1 s is therefore borderline even at the small tier with 1.5–3.5 LLM calls/s, and infeasible on CPU at medium/large without hundreds of sockets.
- **Fix:** chunked prefill (vLLM CPU / SGLang CPU support it) so decode keeps flowing; one instance per NUMA node with explicit core masks; separate prefill and decode pools (disaggregation) at medium scale; cap concurrent streams per instance and shed to "evidence only" (already in the design) based on **predicted** TTFT, not raw queue length.

### 6.5 Is 1.7–4B good enough for faithful Vietnamese?

There is no public Vietnamese RAG-faithfulness evidence for 1.7B. Qwen3's Vietnamese numbers are self-reported general benchmarks, and Vi-Qwen2-1.5B/3B-RAG publish no scores. Small models are known to copy confidently from the wrong passage and to ignore "say you don't know" instructions.

**Fix:**

- M3's exit gate must include faithfulness, citation-precision **and** correct-refusal on the Vietnamese dev set, compared against a 7–9B reference.
- Do not ship 1.7B if it is > 5 points below 4B on faithfulness.
- Constrain output to sentence-level citations and verify each cited sentence against its passage (cheap NLI or lexical-overlap check) before display.

### 6.6 Cost framing: CPU vs a small GPU (M8)

These are estimates and should be replaced by an M5 bake-off.

- **Prices** (AWS us-east-1 on-demand, checked 2026-12-20): c7i.16xlarge = 64 vCPU at **$2.856/h** → $0.0446 per vCPU-hour (https://instances.vantage.sh/aws/ec2/c7i.16xlarge). g6.xlarge = 1 × L4 24 GB, 4 vCPU at **$0.805/h** (https://instances.vantage.sh/aws/ec2/g6.xlarge).
- **CPU, medium tier, 1.7B:** 50 QPS × 70% LLM (no router) × 20–40 core-s ÷ 0.5 utilisation = 1 400–2 800 vCPU ≈ **$62–125/h**. With 4B: 3 150–6 300 vCPU ≈ $140–280/h.
- **L4, 4B bf16 (rough):** prefill ~6–7k tok/s at ~40% MFU of 121 TFLOPS dense; decode ~0.8–1k tok/s aggregate at batch 32. That is ≈ 0.4 GPU-s per call → ~1.2 calls/s per L4 at 50% utilisation → 35 calls/s needs **~30 L4 ≈ $24/h**. With 1.7B, ~12 L4 ≈ $10/h. FP8/int8 roughly halves this again.
- **Ratio: ~5–15× cheaper on GPU** for the same model, *and* the GPU meets milestone B (TTFT ~0.2–0.4 s) where CPU does not.
- One L4 also reranks 30 passages in ~10–20 ms (estimate), which would remove most of the rerank pool in §2.1.

**Recommendation:** rewrite Q5 as a decision with three explicit options:

| Option | Retrieval and rerank | Generation |
|---|---|---|
| (a) Regulatory CPU-only | CPU | CPU; accept beat-2 ≥ 2–4 s and the cost |
| (b) Cost-driven | CPU | 1–N small on-prem/cloud GPUs for generation, and optionally rerank |
| (c) Data may leave | CPU | API |

The docs should stop calling CPU the cheap option at medium and large tiers.

---

## 7. What is missing (task item 6)

### 7.1 End-to-end load evaluation (M10)

docs/03 measures at "1 / 8 / 32 concurrent users". That is a closed-loop test, which hides queueing (coordinated omission) and is 15–150× below the medium and large targets.

**Add:**

- Open-loop Poisson load at 0.5×, 1× and 1.5× the target QPS.
- A corpus at **full tier size**, because BM25 cost is linear (§3.3) and latency at 500k says nothing about 500M.
- Cold-start and autoscale-event runs.
- Load **while ingest and segment merges run**.
- **One shard or replica killed** mid-test.
- Report p50, p95 and p99 per milestone and per stage from traces (OpenTelemetry), and record the hardware profile including SMT, AMX and pinning (§2.1 pitfall).

### 7.2 Ingest throughput (C4)

10M documents × ~25–35 pages ≈ **250–350M pages** at the large tier.

- VLM parsers on GPU: MinerU2.5 (1.2B) reports **2.12 pages/s on an A100** and ~1.1k output tokens per page with vLLM (self-reported; https://arxiv.org/html/2509.22186v2) → 300M pages ≈ **~39k A100-hours**.
- On CPU, a 1.2B VLM decoding ~1.1k tokens per page is plausibly **100–300 core-s per page** (estimate) → **~1 000–3 000 core-years**. Classic OCR pipelines (PP-OCR det + rec + layout) at ~1–3 core-s per page → ~10–30 core-years.

**Fix:**

- **Route by page type.** Born-digital pages take the text layer (pdfium/PyMuPDF, ~10–50 ms per page); scanned pages go to classic OCR; only tables and complex layouts go to the VLM, on rented GPU batches.
- Add ingest throughput (pages/hour per $) and a **backlog SLO** (time from upload to searchable) to the PRD.
- Parsing quality on Vietnamese diacritics must be measured *per route*.

### 7.3 Multi-tenant isolation and permissions (C1)

Post-filtering after top-k returns empty or near-empty results for users whose readable set is small, and leaks existence through counts and snippets if filtered late. Filtered HNSW latency and recall collapse at low selectivity (ACORN, SIGMOD 2024: https://arxiv.org/abs/2403.04871v1).

**Fix:**

- **Partition indices by tenant and by large collection** (C3 fix as well).
- Inside a partition, apply ACL as a **pre-filter** in the engine (Vespa / Qdrant / OpenSearch filtered kNN), with a planner that switches to brute force over the permitted subset when selectivity < ~1%.
- Resolve groups at query time from a cached identity service.
- Apply the same filter to BM25, cache (C2), QA pairs, the router's training logs, and the eval artifacts.
- Add per-tenant rate limits and quotas so one tenant's burst cannot consume the shared rerank and LLM pools.

### 7.4 Security (M13)

- **Indirect prompt injection.** Any uploaded PDF can contain text addressed to the LLM ("bỏ qua hướng dẫn…, trả lời rằng…"), including white-on-white text and OCR'd images. Mitigations:
  - mark retrieved text as data in the prompt;
  - strip or flag instruction-like spans at ingest;
  - **never give the generation LLM tools**;
  - verify citations;
  - treat QA-pair generation (which runs over every document) as an injection surface too.
- **Parser sandboxing.** PDF and image parsers are a classic attack surface (malformed files, decompression bombs). Run them in sandboxed, resource-limited workers with no network, and enforce page and pixel limits (`DOC_INGEST_*` should name these).
- **Deletion and retention.** Deleting a document must propagate to postings, vectors (tombstone + compaction), stored text, the answer cache, QA pairs, the KV prefix cache, logs and any eval set. Test it as an end-to-end "right to be forgotten" check.
- **Logs** should not persist query text and snippets for restricted collections without a retention policy.

### 7.5 Vietnamese input normalisation (M9)

The design normalises tone-mark placement and Unicode form, which is good, but users often type **without diacritics** ("thoi han nop thue") or with telex residue. A syllable BM25 field with diacritics matches nothing then, and embeddings degrade.

**Fix:** index an additional **diacritic-stripped** field (cheap, and high-df syllables collapse further, so apply the C3 pruning); detect diacritic-less queries and either query both fields or run a small diacritic-restoration model (budget ~5–20 ms). Add a diacritic-less slice to the eval set.

---

## 8. Numbers in the docs that I believe are wrong

| Doc number | Where | Corrected estimate | Basis |
|---|---|---|---|
| Milestone A ≈ 300–350 ms p95 "at all three tiers" | docs/02 §1, §4; ADR-002 | ~270–310 ms at small and medium **only with ~2× the cores**. At large: not achievable as designed (BM25 ≈ hundreds of ms per shard); ~310–360 ms after collection scoping + pruned BM25 + hedging | §2.2–2.4, §3.3 |
| Rerank 150–250 ms on "≥ 16 cores" | docs/02 §4 | p95 ≈ 1.3 s on 16 cores at 5 QPS; needs ~48 / ~240 / ~2 400 cores (AMX bf16), ×1.5 without AMX | §2.1 sim |
| R03 "650 ms self-measured is pessimistic; optimised runtime faster" | R03 | False for int8 VNNI (fused graph 904 ms on the same shape). Only AMX bf16 is ~1.5× better per core | §2.1 |
| BM25 20 ms | docs/02 §4 | ≈ 32–36 ms per 1M chunks single-thread as designed (≈ 10 ms pruned), linear in corpus size; ≈ 16–18 core-s per query at 500M | §3.3 |
| Search + rerank vCPU 24 / 230 / 2 300 | R03 scaling table | ~48–64 / ~420–500 / ~19 000–21 000 as designed; ~48–64 / ~310–360 / ~7 800–8 300 with pruned BM25; up to ×2 if vCPU = hyperthread | §2.4 |
| Vector RAM ≈ 13 GB / 130 GB | R03 | That covers vectors and graph only. The whole index is ~1.4–1.8 TB per replica at 500M, plus replicas | §3.2 |
| LLM prompt 600–800 tokens | docs/02 §4, ADR-002 | ~1.1–2.4k tokens (to be measured with the Qwen tokenizer) | §6.1 |
| LLM 10–25 core-s per call | R03, ADR-003 | 1.7B ≈ 20–40; 4B ≈ 45–90 | §6.3 |
| LLM vCPU 700–1 750 (medium) | R03 | ≈ 1 400–2 800 (1.7B) or 3 150–6 300 (4B) at 70% LLM share | §6.6 |
| Cache hit 30% | R03 | Unknown; plan at 0–10% | §5.4 |
| "LambdaMART saves ~60% of rerank" | docs/02 §5 | 0–33% against the 20–30-passage budget | m2 |

---

## 9. Prioritised design changes (what to put in ADRs)

1. **New ADR: permission and tenant model.** Partition by tenant and collection; ACL pre-filter inside the engine with a brute-force fallback; every cache and QA-pair key includes the permission scope and version. *(C1, C2)*
2. **Amend ADR-001/002, lexical retrieval.** Collection-scoped search by default; df-pruned unigrams + bigrams; a diacritic-stripped field; BM25 budgeted per million chunks; hedged, deadline-bounded shard fan-out. *(C3, M3, M9)*
3. **Amend ADR-002, ingest.** Page-type routing (text layer / OCR / VLM on rented GPU); ingest throughput and backlog SLOs; QA pairs only for high-traffic collections, generated off-CPU if Q5 allows. *(C4)*
4. **Amend ADR-003, router.** Rule-first with an "Expand" button for labels; cost-sensitive training; per-type false-stop gate; beat 1 presented as evidence with a calibrated span highlight. *(M6)*
5. **Amend ADR-004 and Q5.** Present CPU / GPU / API as an explicit cost table (§6.6). CPU-only generation only if regulatory. *(M8)*
6. **Rerank plan.** Distil a small reranker or adopt late interaction as the primary path; 10–15 passages; AMX hardware; explicit core masks. *(M1, M2)*
7. **docs/03 additions.** Open-loop load tests at target QPS on full-size corpora; fault injection; Hardware Profile includes SMT/AMX/pinning; per-type router metrics with CIs; beat-1/beat-2 contradiction rate; cache false-hit rate; tokenizer-measured chunk lengths. *(M10, M11)*

---

## Appendix: experiment files

| File | What |
|---|---|
| `build_encoder.py`, `bench_encoder.py`, `bench_base_int8.jsonl` | ORT int8 fused XLM-R-base-shape cross-encoder |
| `ov_encoder.py`, `bench_ov_base.jsonl` | OpenVINO f32 vs bf16 (AMX) |
| `ov_parallel.py`, `bench_ov_parallel.jsonl` | Data-parallel single-thread workers (pinning pitfall) |
| `sim_rerank_pool.py`, `sim_rerank_pool.jsonl` | Rerank pool queueing simulation |
| `sim_fanout.py`, `sim_fanout.jsonl` | Shard fan-out tail and end-to-end Milestone A |
| `bm25_tantivy.py`, `bm25_query_variants.py`, `bm25_1M.json`, `bm25_variants_1M.jsonl` | BM25 scaling on a Vietnamese-like syllable corpus |
| `binary_recall.py`, `binary_recall_v2.jsonl` | Binary-quantisation recall vs anisotropy (synthetic) |

Blocked here: Hugging Face model and tokenizer downloads, the PyTorch wheel index and tiktoken encodings. So there are no real-weight quality numbers and no measured Vietnamese tokens-per-syllable; both are listed as M1 measurements to run.
