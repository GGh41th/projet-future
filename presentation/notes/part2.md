# Part 2: Indexing and retrieval (Aymen Chahed)

Slides 9 to 14, target **5 min**. Ali hands over to you; you hand over to Ghaith.

The text under each `### N. Title` heading is also copied into the speaker notes of `slides.pptx`.
Keep the headings in sync with the deck: the build fails otherwise.

| Slide | Title | Time |
|---|---|---|
| 9 | Part 2 divider | 0:10 |
| 10 | Architecture | 1:00 |
| 11 | BM25 | 0:50 |
| 12 | Embeddings and hybrid search | 1:00 |
| 13 | Routing | 0:50 |
| 14 | Reranking | 1:10 |

## Slide by slide

### 9. Part 2: Indexing and retrieval
- "Thanks, Ali. I'll explain how a question finds the right chunks among almost five thousand."

### 10. Architecture
- Top row, offline, done once per corpus: Word files → parse and chunk (Ali's part) → indexes.
- Bottom row, online, for every question: routing → retrieval → reranking → generation → answer with citations, or a refusal.
- The dashed arrow: retrieval reads the indexes built offline.
- Important message: **we trained nothing**. Every component is an algorithm (BM25, rank fusion, rules) or a pretrained model used as is. That is what RAG is about: the knowledge lives in the documents, not in model weights.
- The same code builds three collections from the registry: core, core + 23.502, and Rel-17 + Rel-18.

### 11. Lexical index: BM25
- BM25 is the classic keyword ranking function (k1 = 1.2, b = 0.75), implemented with the `bm25s` library.
- English stop words and Snowball stemming, so "registered" matches "registration".
- Our tokenizer keeps 1-character tokens; otherwise "cause #9", "N2" or "Rel 17" lose their key token.
- Why BM25 first: 3GPP questions are full of exact identifiers (T3510, REGISTRATION ACCEPT, 5QI) and BM25 matches them exactly; it needs no GPU, and it is explainable.
- Its weak spot is paraphrase: "What is an S-NSSAI made of?" while the spec says "is comprised of". BM25 misses that one (S23-03 in our test set).

### 12. Embeddings and hybrid search
- Dense retrieval fixes paraphrases: a pretrained model maps question and passage to vectors; similar meaning, close vectors.
- Four pretrained models are wired in: bge-base-en (default), e5-base (comparison), bge-m3 (multilingual, for French questions), MiniLM (fast baseline). Each uses the query/passage prefixes from its model card.
- Vector store: one normalised float16 matrix per document and model, saved as `.npy`. Under 9,000 vectors, an exact dot product takes milliseconds, so we don't need FAISS or a vector database.
- Hybrid search uses Reciprocal Rank Fusion: each list contributes 1 / (60 + rank). It fuses **ranks**, not scores, so BM25 scores and cosine similarities never need calibrating against each other.
- Be honest about the status: implemented, but computing embeddings for all chunks needs a GPU. We will evaluate it in the GPU session with the professor; every number today uses BM25.

### 13. Routing by specification
- The router decides which spec to search, using weighted keyword cues.
- 24.501 cues: 5GMM/5GSM, "cause #n", T3xxx timers, information element, octet, NAS message names. 23.501 cues: architecture, reference points, NF names, QoS flow, 5QI, slice, SSC mode.
- If one spec scores at least 3 times the others, only that spec is searched. If several have signal, each is searched and results are interleaved so both specs are represented. No signal: search everything.
- Examples in the table: cause #9 → 24.501; N4/N11 → 23.501; registration + NAS messages → both; PDU session types → no signal, all.
- Why rules and not a classifier: transparent, no training data, and the app shows the route chosen. Rayenne will show that it routes 27/30 questions correctly, but does not change recall much.

### 14. Reranking with an LLM
- BM25 is good at *finding* candidates but weak at *ordering* them. So we take the top 20 and ask Claude Sonnet to reorder them.
- Listwise, as in RankGPT: the model sees the question and the 20 passages (header + first 160 words) and replies with an ordered JSON list. If the reply is malformed we keep the BM25 order.
- The top 8 go to the answering model.
- Example: for "cause #9", BM25 puts §8.1 Overview first; the reranker puts §A.1 "Causes related to UE identification" first and the coding clause §9.11.3.2 second. Exactly the two sections a human would pick.
- Cost: one extra LLM call, 3–4 seconds. Limit: it can only reorder what BM25 found; if the right clause is not in the top 20, nothing can recover it.
- For the GPU machine, a local cross-encoder (bge-reranker-v2-m3) can replace it.
- **Handover:** "Now that we have the 8 best passages, Ghaith will show how the answer is generated, and the application itself."

## Likely questions

**Why not dense retrieval from the start?**
No GPU on our laptops, and with a Claude Pro subscription only (no API key) we cannot call a hosted embedding API. BM25 + an LLM reranker already reaches MRR 0.83. Dense and hybrid are implemented and planned for the GPU session (`AGENT_RUNBOOK.md`).

**Why k = 60 in RRF?**
It is the value from the original RRF paper (Cormack et al., 2009) and the common default; it flattens the contribution of top ranks so neither list dominates.

**Why 20 candidates and 8 passages?**
20 passages × 160 words fit comfortably in one reranking prompt. 8 passages of ~210 words is about 2,000 words of context: enough for cross-spec questions, small enough for fast answers. Not tuned on the test set.

**Isn't the LLM reranker expensive?**
One call per question (3–4 s). With the cache, re-running an evaluation costs nothing. A cross-encoder is the local alternative.

**What if the router is wrong?**
It fails safe in most cases: if it is unsure it searches several specs. The three routing errors (X-02, X-06, X-10) are cross questions where it searched only one spec.

**Why does routing not improve recall?**
BM25 already ranks the right spec first for most single-spec questions, so restricting the search changes little; routing mainly matters for balancing cross-spec questions.
