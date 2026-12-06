# rag5g: RAG chatbot over the 3GPP 5G specifications

Mini-project, *Futurs réseaux mobiles* (RT5, INSAT 2026–2027). Answers questions in English about the 5G
architecture (TS 23.501) and the NAS protocol (TS 24.501). Each answer uses only text retrieved from these
specifications, and every statement cites the specification and section, for example `[TS 24.501 §A.1]`. When
the corpus has no answer, the bot replies *"I could not find this information in the documents."*

## Corpus (documented versions)

| Doc id | Specification | Version | Release | 3GPP archive | Role |
|---|---|---|---|---|---|
| `ts23501-r18` | TS 23.501 System architecture for the 5GS | 18.12.0 | 18 | `23501-ic0.zip` | core |
| `ts24501-r18` | TS 24.501 NAS protocol for 5GS; Stage 3 | 18.14.0 | 18 | `24501-ie0.zip` | core |
| `ts23502-r18` | TS 23.502 Procedures for the 5GS | 18.14.0 | 18 | `23502-ie0.zip` | bonus |
| `ts23501-r17` | TS 23.501 | 17.15.0 | 17 | `23501-hf0.zip` | bonus (multi-release) |
| `ts24501-r17` | TS 24.501 | 17.18.1 | 17 | `24501-hi1.zip` | bonus (multi-release) |

Everything is declared in `corpus.yaml`. `rag5g ingest` downloads the archives from
`https://www.3gpp.org/ftp/Specs/archive/` and records their SHA-256 in `data/raw/MANIFEST.json`. Collections
(indexes) are `core` (the two mandatory specifications), `core+23502` and `multirel`.

## Installation

Requires Python ≥ 3.12 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync                     # BM25 + Claude pipeline, Streamlit app, evaluation
uv sync --extra local       # + sentence-transformers/torch: dense embeddings, cross-encoder reranker
```

LLM backends (`--llm`):

| Spec | Backend | Setup |
|---|---|---|
| `claude:sonnet`, `claude:opus`, `claude:opus@low` | Claude Code CLI in headless mode (`claude -p`), using your Claude subscription | install Claude Code, run `claude` once and `/login` |
| `ollama:<model>` | local model via Ollama | `ollama pull qwen2.5:7b-instruct`; `OLLAMA_HOST` if it is not on localhost |
| `openai:<model>` | any OpenAI-compatible server (vLLM, llama.cpp, Groq, …) | `OPENAI_BASE_URL`, `OPENAI_API_KEY` |

Every LLM response is cached in `data/cache/llm/`, so re-running an evaluation costs nothing.
Set `RAG5G_NO_CACHE=1` to force new calls.

**Subscription quota.** `claude:*` calls use the same 5-hour usage window as your interactive Claude
sessions. The evaluation commands protect it in three ways:

- Calls are made one at a time (`--workers 1` by default).
- A process stops after `RAG5G_MAX_CALLS` new (uncached) calls; the default is 150. Local calls don't count
  towards this limit: `ollama:*`, and `openai:*` when `OPENAI_BASE_URL` points at this machine (`localhost`).
- Once one call reports a session or rate limit, every remaining call stops immediately.

Each command prints `LLM calls: N new, M cached` when it finishes. If a run stops early, run the same command
again after the reset: calls that already completed come from the cache.

## Running

```bash
uv run rag5g ingest                          # download + parse + chunk all documents (seconds)
uv run rag5g index core core+23502 multirel  # BM25 indexes
uv run rag5g index core --embedder bge-base  # dense vectors (needs --extra local; GPU recommended)

uv run rag5g search "What does cause #9 mean in 5GMM?" --show 300
uv run rag5g ask "Describe the registration procedure and the NAS messages exchanged between the UE and the AMF." \
    --reranker llm:claude:sonnet --llm claude:opus
uv run rag5g app                             # Streamlit demo on http://localhost:8501
```

Retrieval options: `--mode bm25|dense|hybrid`, `--embedder bge-base|e5-base|bge-m3|minilm`,
`--reranker bge-reranker|bge-reranker-base|llm:claude:sonnet`, `--no-routing`, `-k`, `--pool`, `--collection`,
`--release` (only with `multirel`).

## Evaluation

The test set is `eval/testset.yaml`. It has 33 questions: 10 simple TS 23.501, 10 simple TS 24.501, 10 cross-spec
and 3 out-of-corpus. Each has a French translation, gold sections (verified against the text) and a reference
answer. `eval/multirelease.yaml` holds 6 questions comparing Rel-17 and Rel-18.

```bash
uv run rag5g eval-retrieval --grid now                       # BM25 ± routing ± Claude reranker
uv run rag5g eval-retrieval --grid full --embedder bge-base  # adds dense/hybrid ± cross-encoder (local models)
uv run rag5g eval-retrieval --grid now --lang fr             # French questions
uv run rag5g eval-generation --llm claude:sonnet --llm claude:opus --reranker llm:claude:sonnet
uv run rag5g eval-multirelease --reranker llm:claude:sonnet
uv run python scripts/make_figures.py                        # tables + figures for the report
```

Each run writes per-question rows to `results/<retrieval|generation>/runs/` and adds or replaces one row in
`results/<…>/summary.{csv,md}`.

- **Retrieval metrics:** recall@{1,3,5,10} and MRR@10. A retrieved chunk counts as relevant when it belongs to
  the gold clause or one of its sub-clauses. Cross questions have one gold group per specification, so recall is
  the fraction of groups covered. The routing accuracy is also reported.
- **Generation metrics:** the LLM judge (default `claude:sonnet`) scores faithfulness to the context, correctness
  against the reference answer and citation accuracy. Two citation metrics need no LLM: citation validity
  (cited sections that are actually in the context) and gold-citation recall. Refusals are checked against the
  question type (refusal accuracy).

Running on a GPU machine or with local models is described step by step in [`AGENT_RUNBOOK.md`](AGENT_RUNBOOK.md).

## Layout

```
corpus.yaml               documents + collections
src/rag5g/ingest.py       download, DOCX parsing, structural chunking (spec, release, version, section, title, path)
src/rag5g/index.py        BM25 (bm25s) per collection; dense embeddings per document/model (.npy vector store)
src/rag5g/router.py       rule-based routing by specification
src/rag5g/retrieval.py    BM25 / dense / hybrid (RRF), routing, cross-encoder or LLM reranking
src/rag5g/generate.py     prompt, citations, refusal
src/rag5g/llm.py          claude-cli / ollama / openai backends + response cache
src/rag5g/evaluation.py   retrieval, generation and multi-release evaluation
app/app.py                Streamlit demo (answer + sources + route + timings)
eval/                     test sets
results/                  evaluation outputs
report/                   LaTeX report and figures
presentation/             4-presenter slide deck (slides.pptx), its builder, presenter notes (see presentation/README.md)
```
