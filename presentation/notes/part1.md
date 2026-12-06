# Part 1: Context, corpus and ingestion (Ali Dridi)

Slides 1 to 8, target **5 min 15 s**. You open the presentation and hand over to Aymen.

The text under each `### N. Title` heading is also copied into the speaker notes of `slides.pptx`
(PowerPoint: View → Presenter View). Keep the headings in sync with the deck: the build fails otherwise.

| Slide | Title | Time |
|---|---|---|
| 1 | Title | 0:20 |
| 2 | Agenda | 0:25 |
| 3 | Part 1 divider | 0:10 |
| 4 | The problem | 1:00 |
| 5 | Objectives and deliverables | 0:40 |
| 6 | Corpus | 0:50 |
| 7 | Parsing | 0:50 |
| 8 | Structural chunking | 1:00 |

## Slide by slide

### 1. Title
- "Good morning. We present a RAG chatbot over the 3GPP 5G specifications, done for the Futurs réseaux mobiles module with Dr Afif."
- Introduce the four of us by name; say that each person presents one part.
- The screenshot on the right is our actual application, which Ghaith will demo live.

### 2. Agenda
- Four parts, one per presenter: corpus and ingestion (me), indexing and retrieval (Aymen), generation, app and evaluation protocol (Ghaith), results and bonus (Rayenne).
- "We follow the path of a question through the system, from the raw documents to the final answer, then we measure it."

### 3. Part 1: Context, corpus and ingestion
- One sentence only: "First, why this problem, and how we turn 3GPP documents into searchable pieces."

### 4. The problem
- TS 23.501 and TS 24.501 together are **over a million words**, normative, written in English.
- Real questions engineers ask: what does a cause value mean, what is the value of a timer, which messages a procedure uses.
- Many questions need **both** specs: 23.501 is Stage 2 (architecture: the *why*), 24.501 is Stage 3 (NAS protocol: the *how*).
- Why not just ask ChatGPT? It answers fluently but can invent a timer value or a section number. In a normative domain a confident wrong answer is worse than "I don't know".
- RAG (Lewis et al., 2020): retrieve passages from the official text, let the model answer **only** from them, and cite them.

### 5. Objectives and deliverables
- One row per item of the assignment, with what we built for it. Read only the left column aloud and pick one detail per row.
- Corpus: the two prescribed versions. Ingestion: chunks carry the required metadata (spec, release, section, title). Indexing and retrieval: everything asked (vectors, BM25, hybrid, routing, reranking). Generation: English, grounded, cited, explicit refusal. Interface: the web app. Evaluation: 33 questions and every with/without comparison.
- Bonus: TS 23.502, Rel-17 vs Rel-18, French questions and Sonnet vs Opus are done; local models and the multilingual embeddings are ready for the GPU session.

### 6. Corpus: five 3GPP documents
- The two required specs in bold: TS 23.501 V18.12.0 and TS 24.501 V18.14.0, the versions the assignment prescribes.
- Three bonus documents: TS 23.502 (procedures) and the last Rel-17 versions of both core specs.
- All downloaded from the official 3GPP FTP archive; SHA-256 recorded in `data/raw/MANIFEST.json`, all listed in one registry file, `corpus.yaml`.
- Why 23.502 and not 33.501 (security)? Our cross-spec questions are about procedures (registration, PDU session), and 23.502 contains their call flows.
- Chunk counts: 1,832 + 3,000 for the core corpus.

### 7. Parsing the Word source, not the PDF
- 3GPP publishes each spec as a zipped Word file. We read the XML inside the `.docx` directly.
- Headings carry the styles Heading 1 to 9, and their text is "clause number, tab, title". So we get the **exact** clause number (for example 5.5.1.2.4) for every paragraph.
- Tables are kept in reading order, one line per row, cells separated by "|".
- We drop the table of contents, Foreword, References and change history: they would only produce noise hits.
- Why it matters: citations must name the right section, so the section numbers must be exact; and many answers (cause values, timers, message contents) are **in tables**, which PDF extraction scrambles.
- Parsing all five documents takes about 5 seconds on a laptop.

### 8. Structural chunking
- Rule 1: a chunk **never crosses a clause boundary**. One chunk = (part of) one clause.
- Paragraphs of a clause are packed up to about 300 words; a single paragraph longer than 420 words is split with a 60-word overlap.
- Each chunk starts with a header line: spec, release, section number, title, plus the parent headings ("In: …"). That header is also searchable, so a question about "5GMM cause" finds clauses whose *parent* is about 5GMM causes.
- Why ~300 words: about one typical clause, under the 512-token limit of embedding models, and 8 chunks fit easily in the prompt. We did not tune it on the test set.
- Point to the right side: a real chunk, §A.1, which is exactly what answers "what does cause #9 mean".
- Numbers: 4,832 chunks in the core corpus, 210 words on average, 480 at most.
- **Handover:** "Now that we have chunks, Aymen will explain how we find the right ones for a question."

## Likely questions

**Why not use LangChain / LlamaIndex loaders?**
Their generic loaders treat the document as flat text. We needed the exact 3GPP clause numbers for citations and table rows kept together; our parser and chunker (`src/rag5g/ingest.py`, about 250 lines) does that with only `lxml`.

**Why not a fixed-size sliding window?**
It cuts clauses in the middle and mixes two sections in one chunk, so the citation would be ambiguous. Clause-bounded chunks give one section per chunk.

**What happens to figures?**
Figures (call-flow diagrams) are images in the Word file; we keep their caption only. That is a known limitation (Rayenne mentions it).

**Why these exact versions?**
The assignment prescribes TS 23.501 V18.12.0 and TS 24.501 V18.14.0. The registry records the archive name and SHA-256 of every file, so a run is reproducible.

**What is "over a million words" based on?**
The parsed text of the two Rel-18 specs: about 1.15 million words over the 4,832 chunks (this includes the short header line of each chunk), after removing the table of contents and front matter.

**Why keep 1-character tokens?** (if asked early; it is Aymen's slide)
3GPP has meaningful short tokens: "#9", "N2", "N4". Default tokenizers drop them.
