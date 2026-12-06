# Part 3: Generation, application and evaluation protocol (Ghaith Gtari)

Slides 15 to 22, target **7 min including a 3-minute live demo**. Aymen hands over to you; you hand over to Rayenne.

The text under each `### N. Title` heading is also copied into the speaker notes of `slides.pptx`.
Keep the headings in sync with the deck: the build fails otherwise.

| Slide | Title | Time |
|---|---|---|
| 15 | Part 3 divider | 0:10 |
| 16 | A grounded prompt | 0:50 |
| 17 | LLMs without an API key | 0:40 |
| 18 | Web application | 0:40 |
| 19 | Every citation opens its source | 0:30 |
| 20 | Live demo | 3:00 |
| 21 | Test set | 0:40 |
| 22 | Metrics | 0:50 |

## Before the presentation (demo setup)

1. On the demo laptop, in the project folder: `uv run rag5g app`. It opens on http://localhost:8501.
2. **Warm the cache**: ask the five demo questions once before the session. Cached answers come back instantly; a new question uses the Claude subscription (about 2 calls, 7–10 s) and needs internet.
3. Keep the browser zoom at 110–125 % so the room can read it. Close other tabs.
4. Check `claude -p "hi"` works in a terminal (logged in, quota not exhausted).
5. Fallback if anything fails: the screenshots on slides 18, 19, 28, 29 and the backup slide B5 show every demo step.

## Slide by slide

### 15. Part 3: Generation, application and evaluation
- "Thanks, Aymen. Now: how the answer is written, the application, and how we evaluate it."

### 16. A grounded prompt
- Seven rules in the system prompt. The key ones: use only the excerpts (no prior knowledge), cite every statement as [TS spec §section], and if the answer is not in the excerpts, reply with the exact refusal sentence.
- Rule 5 handles partial information: answer what is there, say what is missing. Rule 6 keeps 3GPP terms verbatim (no paraphrasing "5GMM").
- Every excerpt in the prompt is labelled with spec, version, release and section, so the model can only cite what it was given.
- After generation, we extract citations with a regex and check them against the retrieved sections. A citation to a section that was not retrieved is flagged as invalid.
- Point at the screenshot: an out-of-corpus question (UE power class, which is in TS 38.101-1) gets the exact refusal sentence.

### 17. LLMs without an API key
- We have no API key, only a Claude Pro subscription. Claude Code has a headless mode, `claude -p`, which we call with tools disabled. That's the `claude:sonnet` and `claude:opus` backends.
- The same interface supports `ollama:` and `openai:` (any OpenAI-compatible server such as vLLM) for the local models on the GPU machine.
- Protecting the quota: every response is cached on disk; calls are sequential; at most 150 new calls per command; the run stops at the first usage-limit error and resumes from the cache.
- Lesson learned: one early run with parallel workers (about 355 calls) used up the 5-hour usage window.

### 18. Web application
- Streamlit app, started with `uv run rag5g app`.
- (1) Sidebar: corpus, retrieval mode, reranker, routing, number of passages, answer model. Every ablation in our evaluation can be reproduced from here.
- (2) Citation chips after each statement. (3) The meta line: route chosen, timings, tokens, and whether it came from the cache. (4) The 8 sources, cited ones marked.

### 19. Every citation opens its source
- Clicking a chip opens the excerpt the model actually read, not a link to a 600-page document.
- Each source card shows version and release, its BM25 rank and reranker rank (here BM25 rank 2 → reranked first), and the clause path.
- "This is what makes the answer checkable: a reviewer can verify each sentence in a few seconds."
- Then: "Let me show it live." Switch to the browser.

### 20. Live demo
- Run the five steps below (full demo script in `presentation/notes/part3_ghaith_gtari.md`). Talk while it loads; never wait in silence.
- 1. Cause #9: show chips, click one, show §A.1.
- 2. SSC mode question: point at the route "both specs" and citations from 23.501 and 24.501.
- 3. French question about the NRF: the answer comes back in English, cited.
- 4. UE power class 3: explicit refusal; the excerpts are still shown.
- 5. Switch corpus to "Rel-17 and Rel-18 side by side": Network Slice Replacement is answered on Rel-18, refused on Rel-17.
- Back to the slides: "So that is the system. Now, how do we know it works?"

### 21. Test set
- 33 questions written by us: 20 simple (10 per spec), 10 cross-spec, 3 out of corpus (their answers are in RAN specs we did not index: 38.211, 38.101-1, 38.212).
- Each question has gold section(s) and a reference answer, **checked in the spec text**, plus a French translation.
- We wrote them without looking at retrieval results, and did not tune the router afterwards, to avoid fitting the system to the test.
- Plus 6 questions for the Rel-17 vs Rel-18 bonus.

### 22. Metrics
- Retrieval, on the 30 in-corpus questions: recall@k (share of gold groups in the top k; a cross question where only one spec is found scores 0.5), MRR (1 / rank of the first relevant chunk), routing accuracy.
- Generation, on all 33: an LLM judge (Claude Sonnet) scores faithfulness (are claims supported by the excerpts), correctness (vs the reference answer) and citation accuracy, each in [0, 1]. Three metrics need no model: citation validity, gold-citation recall, refusal accuracy.
- Decision rule: paired bootstrap over questions, 95 % interval. We only claim a difference when the interval excludes zero; with 33 questions, differences under about 0.05 are noise.
- **Handover:** "Rayenne will now show what these metrics say."

## Demo script (slide 20)

| # | What to do | What to say | Expect |
|---|---|---|---|
| 1 | Click the example **Cause #9 in 5GMM** | "A simple Stage 3 question." | Answer: "UE identity cannot be derived by the network", chips TS 24.501 §A.1 and §9.11.3.2; route TS 24.501. Click a chip: the §A.1 card opens. |
| 2 | Type: *Who selects the SSC mode of a PDU session, and how is it signalled in the 5GSM messages?* | "A cross-spec question: the *who* is in 23.501, the *how* in 24.501." | SMF selects it (TS 23.501 §5.6.9.3); signalled in PDU SESSION ESTABLISHMENT ACCEPT (TS 24.501 §6.4.1.3). |
| 3 | Click **Rôle du NRF** | "Questions can be in French; answers are always in English." | NRF: NF and service discovery, NF profiles, status notification (TS 23.501 §6.2.6.1, §6.3.1). |
| 4 | Click **Out of corpus: UE power class 3** | "This is in TS 38.101-1, which we did not index." | "I could not find this information in the documents." |
| 5 | Sidebar → Corpus: **Rel-17 and Rel-18 side by side**, Release **Rel-18**; type *What is Network Slice Replacement and when is it triggered?* Then switch Release to **Rel-17** and ask again. | "Network Slice Replacement is a Rel-18 feature." | Rel-18: answered from §5.15.19 (NSSF, PCF or OAM trigger). Rel-17: refused. |

If a question takes long: explain the meta line while waiting (route, retrieval, rerank, generation time).
If the quota is exhausted, the app shows the error in the chat; switch to the screenshots.

## Likely questions

**Why does a French question work with BM25?**
Acronyms (NRF, AMF) match. For longer French questions recall drops (recall@5 0.52 → 0.23–0.27); multilingual embeddings (bge-m3) are the fix, planned for the GPU session.

**Isn't it biased that Sonnet judges Sonnet?**
Yes, that is a limitation we state. Mitigations: three metrics need no judge (citation validity, gold-citation recall, refusal accuracy), every comparison is paired on the same questions, and the judge sees a reference answer we wrote. Planned: human rating of a subset.

**Why the exact refusal sentence?**
It makes refusals machine-detectable, so refusal accuracy can be measured exactly without a judge.

**How do you detect an invalid citation?**
A regex extracts every [TS xx.xxx §n.n] from the answer and compares the (spec, section) with the sections of the 8 excerpts. Validity is 0.99–1.00 on all runs.

**How much did the evaluation cost?**
Nothing extra: it runs on the subscription. All reported runs are cached in `data/cache/llm/`, so re-running reproduces the numbers with zero new calls.

**Does the app work offline?**
Retrieval does; generation needs either Claude (internet) or a local model through Ollama or an OpenAI-compatible server.
