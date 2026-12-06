# Agent runbook: local models and GPU experiments

This file is for an AI agent (or a person) picking up the project on a GPU machine. It explains how the
language models are wired, how to plug in other local models, and which work is still waiting for a GPU.
Read `README.md` first for the install, the commands and the repository layout.

## Where the project stands

Everything so far ran on a CPU laptop, with **BM25 + Claude (Sonnet/Opus through `claude -p`)** only. The
user chose to defer every local model (embeddings, cross-encoder, local LLM) to a session on a GPU machine.

| Component | Code | Status | Needs a GPU? |
|---|---|---|---|
| Parsing, structural chunking, BM25, routing | `ingest.py`, `index.py`, `router.py` | done, evaluated | no |
| Claude generation, listwise reranker, judge | `llm.py`, `retrieval.py`, `evaluation.py` | done, evaluated | no (subscription) |
| Dense embeddings + vector store | `index.py` (`EMBEDDERS`) | implemented, **never run** | strongly recommended |
| Hybrid search (BM25 + dense, RRF) | `retrieval.py` | implemented, **never run** | needs the embeddings |
| Cross-encoder reranker | `retrieval.py` (`CROSS_ENCODERS`) | implemented, **never run** | strongly recommended |
| Local LLMs (`ollama:`, `openai:`) | `llm.py` | request/response path tested against a fake server only | yes, in practice |

Gaps against the assignment that this session closes:

- **Required steps 3 and 4**: "embeddings (English model) + vector store" and "hybrid search" exist in code but
  have no results, so the required comparison *with vs without hybrid search* is missing.
- **Bonus**: bge-m3 for French questions, the embedding-model comparison, and the API-vs-local LLM comparison.

Your job: run these, add their rows to the existing result tables, then update the report and the slides.

## 0. Rules

- Do **not** delete `data/cache/llm/`. It holds every Claude answer and judgement produced so far; re-running an
  existing configuration costs nothing only because of this cache. Do not delete `results/` either.
- Do not edit `eval/testset.yaml`. The gold sections were written independently of the retriever; tuning the
  router or the chunking against it would leak test information. If you find a wrong gold section, fix it in a
  separate commit and say so in the report.
- Claude calls draw on the user's subscription quota, shared with their interactive use. Keep `--workers 1` for
  any command that calls Claude, and leave `RAG5G_MAX_CALLS` at its default (150 new Claude calls per command).
  A command stops early with exit code 2 when the budget or the session limit is hit; re-run the same command
  after the reset and completed calls come from the cache.
- Every evaluation command adds or replaces one row in `results/{retrieval,generation}/summary.csv`, keyed by
  run name. Never edit these files by hand.

## 1. How language models are called

`get_llm(spec)` in `src/rag5g/llm.py` returns a backend from a spec string. The same spec syntax is used in
three places:

| Role | Where | Flag |
|---|---|---|
| Answer generator | `rag5g ask`, `eval-generation`, `eval-multirelease`, app "Answer model" | `--llm <spec>` |
| Listwise reranker | `rag5g search/ask`, every `eval-*` command | `--reranker llm:<spec>` |
| Judge (correctness, faithfulness, citation accuracy) | `eval-generation`, `eval-judge`, `eval-multirelease` | `--judge <spec>` (`none` to skip) |

| Spec | Backend | Configuration | Counts towards `RAG5G_MAX_CALLS` |
|---|---|---|---|
| `claude:sonnet`, `claude:opus`, `claude:opus@low` | Claude Code CLI, headless | `claude` logged in (`claude`, then `/login`) | yes |
| `ollama:<tag>` | Ollama `POST /api/chat` | `OLLAMA_HOST` (default `http://localhost:11434`) | no |
| `openai:<model>` | OpenAI-compatible `POST /chat/completions` (vLLM, llama.cpp, LM Studio, hosted APIs) | `OPENAI_BASE_URL`, `OPENAI_API_KEY` | no if the base URL is `localhost`, `127.0.0.1`, `::1` or `0.0.0.0`; yes otherwise |

**Claude without an API key.** `ClaudeCLI` runs, from the system temp directory so that no project settings leak
in:

```
claude -p --model <m> --system-prompt <system> --tools "" --safe-mode --no-session-persistence --output-format json
```

with the user prompt on stdin. It reads `result` and the token `usage` from the JSON output, retries 3 times,
and raises `QuotaExhausted` as soon as the output mentions a limit or a 429, which stops the whole command.

**Local backends** run at temperature 0. `Ollama` asks for `num_ctx=16384` (the prompt with 8 passages is about
6k tokens). Both return the token counts reported by the server.

**Cache.** Every completion is stored in `data/cache/llm/<xx>/<sha256>.json`, keyed by (spec, system prompt, user
prompt). `RAG5G_NO_CACHE=1` forces new calls (results are still written). The `openai:` spec includes the base
URL, so the same model behind a different URL or port is a different cache entry.

## 2. Setup on the GPU machine

### 2.1 Files that are not in the repository

The git repository holds the code, the test sets, the results and the cached Claude responses. Large files that
can be rebuilt or downloaded are excluded by `.gitignore`, so after `git clone` you must fetch or rebuild them:

| Path | Size | How to get it | Needed for |
|---|---|---|---|
| `.venv/` | ~0.5 GB, several GB with CUDA torch | `uv sync --extra local` | everything |
| `data/raw/*.zip`, `data/raw/*.docx` (5 specs) | ~78 MB | `uv run rag5g ingest`: downloads from https://www.3gpp.org/ftp/Specs/archive (paths in `corpus.yaml`) and extracts the `.docx` | ingestion |
| `data/processed/*.jsonl` (chunks) | ~19 MB | `uv run rag5g ingest` (about 5 s after the download) | every command, including `eval-judge` and the app |
| `data/index/bm25/` | ~13 MB | `uv run rag5g index core core+23502 multirel` (also built automatically on first use) | BM25 search |
| `data/index/emb/` | new | `uv run rag5g index ... --embedder <key>` (section 5.1) | dense and hybrid search |
| Hugging Face models (embedders, cross-encoders) | a few GB in total | downloaded automatically on first use into `~/.cache/huggingface` (set `HF_HOME` to move it) | dense search, reranking |
| Local LLM weights | 4–9 GB per model | `ollama pull <tag>`, or downloaded by `vllm serve` | local generation |
| `projet07_report.pdf` | 3.4 MB | the report template from the course; ask the user for it | only to check the report style |

Internet access to `www.3gpp.org` and `huggingface.co` is required. If the GPU machine has none, copy
`data/raw/` (and `~/.cache/huggingface/` if possible) from a machine that has it: `ingest` downloads an archive
only if it is absent.

After `ingest`, check that you got the same documents as the reported results:

```bash
git diff --exit-code data/raw/MANIFEST.json     # must print nothing: same SHA-256 for every archive
```

`ingest` rewrites `MANIFEST.json` with the SHA-256 of each archive it has, so a difference means a different file.
This matters: cached Claude responses are keyed by the prompt text, which contains the chunk text. Different
documents mean different chunks, so every evaluation would miss the cache, spend new Claude calls, and stop being
comparable with the existing rows.

Never delete or regenerate what *is* in the repository: `data/raw/MANIFEST.json`, `data/cache/llm/`, `results/`.

### 2.2 Environment and indexes

```bash
uv sync --extra local          # installs sentence-transformers + torch
uv run python -c "import torch; print(torch.__version__, torch.cuda.is_available())"   # must print True
nvidia-smi --query-gpu=name,memory.total --format=csv                                    # record this in the report
uv run rag5g ingest            # idempotent; raw archives are re-downloaded only if data/raw is missing
uv run rag5g index core core+23502 multirel
```

If `torch.cuda.is_available()` is False, install the CUDA build of torch that matches the driver (see
https://pytorch.org/get-started/locally/), for example
`uv pip install torch --index-url https://download.pytorch.org/whl/cu128`.

sentence-transformers places models on CUDA automatically; there is no device option in the code. Use
`CUDA_VISIBLE_DEVICES=1` to pick another GPU.

For local LLMs, install one server:

- **Ollama** (simplest): install from https://ollama.com, then `ollama pull qwen2.5:7b-instruct`.
- **vLLM** (faster for many questions): `uv pip install vllm` in a separate environment, then
  `vllm serve Qwen/Qwen2.5-7B-Instruct --max-model-len 16384 --port 8000`.

Is `claude` logged in on this machine? If not, run generation with `--judge none` here, copy `results/` back to
the laptop, and run `eval-judge` there (section 5.4).

## 3. Smoke tests (about 2 minutes)

The dense, hybrid and cross-encoder paths in `src/rag5g/index.py` and `src/rag5g/retrieval.py` have never been
executed. Check them with the smallest models first:

```bash
uv run rag5g index core --embedder minilm
uv run rag5g search "What does cause #9 mean in 5GMM?" --mode dense  --embedder minilm
uv run rag5g search "What does cause #9 mean in 5GMM?" --mode hybrid --embedder minilm --reranker bge-reranker-base
```

Expected: the top hits include `TS 24.501 §A.1` and/or `§9.11.3.2`. Fix any crash before going further. Likely
spots: `sentence_transformers` API changes (`SentenceTransformer.encode` arguments, `CrossEncoder.predict`), and
dtype or shape issues in `Collection.dense_matrix`.

Then check one local LLM, as generator and as reranker (no Claude call):

```bash
uv run rag5g ask "What does cause #9 mean in 5GMM?" --llm ollama:qwen2.5:7b-instruct --reranker llm:ollama:qwen2.5:7b-instruct
# or, with vLLM:
OPENAI_BASE_URL=http://localhost:8000/v1 uv run rag5g ask "What does cause #9 mean in 5GMM?" --llm openai:Qwen/Qwen2.5-7B-Instruct
```

Expected: an English answer that cites `[TS 24.501 §A.1]`, and `cached=False` on the last line.

## 4. Configuring other local models

### 4.1 Local LLMs

No code change is needed: any model your server exposes is usable through its spec string.

- **Ollama**: `ollama pull <tag>`, then `--llm ollama:<tag>`. Check tags at https://ollama.com/library and with
  `ollama list`. Candidates: `qwen2.5:7b-instruct`, `llama3.1:8b`, `qwen2.5:14b-instruct` (16 GB VRAM or more).
- **vLLM**: `vllm serve <hf-repo> --max-model-len 16384`; `export OPENAI_BASE_URL=http://localhost:8000/v1`;
  then `--llm openai:<hf-repo>`. The model name must equal the served name (see `GET /v1/models`).
- **llama.cpp**: `llama-server -m model.gguf -c 16384 --port 8080`; `OPENAI_BASE_URL=http://localhost:8080/v1`.
- **LM Studio**: start its local server; `OPENAI_BASE_URL=http://localhost:1234/v1`.
- **In the web app**: set the environment variables before `uv run rag5g app`, then choose *Answer model →
  Other…* and type the spec. The app's reranker list offers Claude, none and the cross-encoders; a local LLM
  reranker is available from the CLI (`--reranker llm:ollama:<tag>`).
- **Context length**: the prompt is about 6k tokens. If VRAM is short, lower `num_ctx` in `Ollama.__init__`
  (8192 still fits) or `--max-model-len` in vLLM. Do not reduce `-k`, which would change the experiment.
- **Parallelism**: keep `--workers 1`. Local servers have no quota, but the embedding model and the
  cross-encoder are shared between worker threads and that path has never been tested; 33 questions on a 7B
  model take a few minutes sequentially anyway.
- **A server on another host** counts as metered under the rule in section 1. If it is free, raise
  `RAG5G_MAX_CALLS` for that command only, and only with `--judge none` so that no Claude call is involved.
- **Using a local model as judge** (`--judge ollama:<tag>`) works, but its scores are not comparable with the
  existing rows judged by `claude:sonnet`. Report that as a separate experiment if you do it.

What to watch with small local models:

- **Refusal sentence.** They may not reproduce the exact refusal sentence. `is_refusal` in
  `src/rag5g/generate.py` matches the core phrase in lower case. If a model paraphrases it (look for
  `refusal_correct = 0` on the `O-*` rows), report it as a model behaviour. Do not loosen the matcher.
- **Citation format.** They may cite `[Excerpt 3]` instead of `[TS 24.501 §x]`. That shows up as
  `n_citations = 0` and `citation_accuracy = 0` from the judge, which is the intended penalty.
- **Language.** French questions must still get English answers (rule 1 of `SYSTEM_PROMPT`).

### 4.2 Embedding models

Models are registered in `EMBEDDERS` in `src/rag5g/index.py`:

```python
Embedder("gte-base", "thenlper/gte-base", query_prefix="", passage_prefix="", max_seq_length=512)
```

- `key` is the name used in `--embedder` and in `data/index/emb/<key>/`. `hf_name` is the Hugging Face repo.
- Copy the query/passage prefixes from the model card: e5 needs `query: ` / `passage: `, bge-en an instruction
  on queries only, bge-m3 none. Wrong prefixes silently lower recall.
- `max_seq_length`: chunks average ~210 words, up to ~480 words (~650 tokens). At 512, the longest chunks are
  truncated; bge-m3 accepts 1024 or more.
- Models that require `trust_remote_code=True` (for example some nomic, jina or gte-Qwen models) need that
  argument added in `_load_st`; models that need extra arguments to `encode` need a change in
  `embed_document` and `Collection.dense_scores`.
- Then: `uv run rag5g index core core+23502 multirel --embedder <key> --batch-size 64`. Vectors are stored per
  document (`<doc_id>.npy`, float16, L2-normalised) with a `.fingerprint`; collections reuse them. If the
  chunking changes, search raises an error until you re-index.
- The search is an exact dot product in numpy (8,786 chunks in the largest collection), so no FAISS or
  vector database is needed.
- The app offers *Hybrid* and *Dense* as soon as one embedder has vectors for every document of the selected
  corpus, and lists those embedders.

### 4.3 Cross-encoder rerankers

Registered in `CROSS_ENCODERS` in `src/rag5g/retrieval.py` (key → Hugging Face repo), used with `--reranker
<key>`. To show a new one in the app, also add a label to `RERANKER_LABELS` in `app/app.py`. In `eval-retrieval`,
`--reranker <key>` replaces the reranker of every grid row that reranks (the `full` grid uses `bge-reranker` by
default).

### 4.4 Approximate model sizes

| Model | Role | Parameters | VRAM (approx.) |
|---|---|---|---|
| `all-MiniLM-L6-v2` (`minilm`) | embeddings, smoke test | 22M | < 1 GB |
| `bge-base-en-v1.5`, `e5-base-v2` | embeddings | ~110M | ~1 GB |
| `bge-m3` | multilingual embeddings | ~568M | ~3 GB |
| `bge-reranker-base` / `bge-reranker-v2-m3` | cross-encoder | 278M / 568M | ~1–3 GB |
| `qwen2.5:7b-instruct`, `llama3.1:8b` (Ollama, 4-bit) | generator | 7–8B | ~6–8 GB with a 16k context |
| `qwen2.5:14b-instruct` (Ollama, 4-bit) | generator | 14B | ~11–13 GB with a 16k context |

These are orders of magnitude for planning; check the actual use with `nvidia-smi` or `ollama ps`.

## 5. GPU work plan

Do the steps in order. Claude call estimates assume nothing is cached yet.

### 5.1 Embeddings (no Claude call)

```bash
uv run rag5g index core core+23502 multirel --embedder bge-base --embedder e5-base --embedder bge-m3 --batch-size 64
```

### 5.2 Retrieval ablations (no Claude call)

The `full` grid is {bm25, dense, hybrid} × {no rerank, `bge-reranker` = BAAI/bge-reranker-v2-m3} × {routing
off, on}. BM25 rows are computed once; dense and hybrid rows once per `--embedder`.

```bash
uv run rag5g eval-retrieval --grid full --embedder bge-base --embedder e5-base --embedder bge-m3   # hybrid vs not, embedder comparison
uv run rag5g eval-retrieval --grid full --embedder bge-m3 --lang fr                                # French questions
uv run rag5g eval-retrieval --grid full --embedder bge-base --collection core+23502
```

Hybrid search fuses the top `5 × max(pool, k)` candidates of each retriever by reciprocal rank fusion
(`rrf_k=60`); the reranker re-scores the top `pool=20` fused candidates. The existing BM25 + Claude-reranker
rows are already in `summary.csv` (`--grid now` reproduces them from the cache).

### 5.3 Choose the reference pipeline

Pick the best configuration by `all_recall@5` and `all_mrr` in `results/retrieval/summary.md` (`core` / `en`
rows). It will most likely be `hybrid` + `bge-reranker` (with or without routing). Call it **REF**. If REF beats
the current default (bm25 + Claude reranker), update the defaults of `--mode` and `--reranker` in
`src/rag5g/cli.py` (`_retrieval_args`) and `src/rag5g/evaluation.py`, and the default sidebar choices in
`app/app.py`.

### 5.4 Local LLMs vs Claude (bonus "API vs local model")

Generate without judging (no Claude call), then judge with the same judge as the existing rows (`claude:sonnet`),
so that the scores are comparable:

```bash
REF="--mode hybrid --embedder bge-base --reranker bge-reranker"        # adapt to the REF chosen in 5.3
uv run rag5g eval-generation --llm ollama:qwen2.5:7b-instruct $REF --judge none
uv run rag5g eval-generation --llm ollama:llama3.1:8b       $REF --judge none
ls results/generation/runs/                                  # note the run names just written
uv run rag5g eval-judge <run-name-1> <run-name-2>            # about 30 Claude calls per run
```

For a like-for-like comparison, run Claude on REF retrieval too (about 33 generation + 30 judge calls each; one
per command, and check the printed `LLM calls:` line):

```bash
uv run rag5g eval-generation --llm claude:sonnet $REF
uv run rag5g eval-generation --llm claude:opus   $REF
```

Record latency only together with the GPU name: latency columns are comparable only on the same hardware.

### 5.5 French questions (bonus "multilingual")

```bash
uv run rag5g eval-generation --llm claude:sonnet --mode hybrid --embedder bge-m3 --reranker bge-reranker --lang fr
```

Answers must stay in English; check a few rows in `results/generation/runs/*__fr.jsonl`.

### 5.6 Optional: release comparison on REF retrieval

```bash
uv run rag5g eval-multirelease --mode hybrid --embedder bge-base --reranker bge-reranker   # about 24 Claude calls
```

## 6. Report and presentation

```bash
uv run python scripts/make_figures.py      # regenerates report/tables/*.tex and report/figures/*.pdf
cd report && ~/.local/bin/tectonic main.tex
cd .. && uv run python presentation/build_slides.py   # charts and tables in slides.pptx read results/ directly
```

The tables and the deck's charts update automatically; the prose does not. Update in `report/sections/body.tex`:

- §4.3 (retrieval): whether hybrid beats BM25, whether the cross-encoder matches the Claude reranker (quality vs
  latency vs cost), and the embedding-model comparison.
- §4.5 (models): the local-LLM rows and the API-vs-local trade-off (quality, latency, cost, privacy).
- §4.6 (bonus): the bge-m3 French results.
- Abstract, conclusion and limitations: remove "not yet run on GPU" statements that are no longer true.

In the deck, update the hard-coded claims in `presentation/build_slides.py` (part 4 slides, "Embeddings and
hybrid search" status line, "Limitations and perspectives") and the numbers in `presentation/notes/part4_*.md`.
Add a slide for the dense/hybrid and local-LLM results if they change the conclusions.

Every number quoted in prose must come from `results/**/summary.csv`. Do not round in a way that changes a
ranking.

## 7. Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `FileNotFoundError: missing or stale <key> embeddings` | vectors missing or chunking changed: `uv run rag5g index <collection> --embedder <key>` |
| `torch.cuda.is_available()` is False | CPU build of torch: reinstall the CUDA build (section 2) |
| `ConnectionError` on `localhost:11434` / `:8000` | the Ollama or vLLM server is not running, or `OLLAMA_HOST` / `OPENAI_BASE_URL` is wrong |
| HTTP 404 from `/chat/completions` | `OPENAI_BASE_URL` must end with `/v1`; the model name must match `GET /v1/models` |
| vLLM HTTP 400 "maximum context length"; Ollama answers that ignore the question | the server context is smaller than the prompt (Ollama truncates silently): raise `--max-model-len` / `num_ctx` |
| `STOPPED: call budget RAG5G_MAX_CALLS=150 reached` (exit 2) | expected protection: re-run the same command, completed calls come from the cache |
| `STOPPED: ... limit` (exit 2) | Claude usage window exhausted: wait for the reset, then re-run |
| CUDA out of memory while indexing | lower `--batch-size` (e.g. 16) |

## Known limitations to keep in mind

- **Routing** is rule-based (`src/rag5g/router.py`). It routes 90% of questions acceptably but almost never
  selects TS 23.502 for cross questions, so on `core+23502` it hides the procedures spec (see `hit23502@10`).
  This is a reported finding, not something to tune against the test set.
- **Parsing.** Bit-pattern columns in 24.501 coding tables are flattened into `0 | 1 | …` rows. Value names are
  preserved, bit positions only approximately.
- **Judge bias.** The judge is a single model (Claude Sonnet), which also judges its own answers. Keep the same
  judge for every row so that comparisons stay fair, and mention self-preference bias in the limitations.
