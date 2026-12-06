# Part 4: Results, bonus and limitations (Rayenne Abid)

Slides 23 to 31, target **6 min**, then you lead the Q&A with the backup slides B1–B5. Ghaith hands over to you.

The text under each `### N. Title` heading is also copied into the speaker notes of `slides.pptx`.
Keep the headings in sync with the deck: the build fails otherwise.

| Slide | Title | Time |
|---|---|---|
| 23 | Part 4 divider | 0:10 |
| 24 | Retrieval results | 1:00 |
| 25 | Generation results | 1:00 |
| 26 | Where the errors come from | 0:45 |
| 27 | Bonus 1: TS 23.502 | 0:45 |
| 28 | Bonus 2: Rel-17 vs Rel-18 | 0:45 |
| 29 | Bonus 3: French and LLM comparison | 0:40 |
| 30 | Limitations and perspectives | 0:40 |
| 31 | Conclusion | 0:30 |

## Slide by slide

### 23. Part 4: Results, bonus and limitations
- "Thanks, Ghaith. Here is what the evaluation says."

### 24. Retrieval results
- Chart: BM25 alone vs BM25 + the Sonnet reranker, on the 30 in-corpus questions.
- The reranker is the component that matters: MRR goes from 0.44 to 0.83, an increase of 0.39 with a 95 % interval of [+0.26, +0.54], clearly above zero. Recall@1 goes from 0.25 to 0.68: the first passage is now the right one two times out of three.
- Routing: correct for 27 out of 30 questions, but recall changes by only ±0.02 and the interval touches zero, so we do not claim an effect.
- The hard limit: for 5 of 30 questions, no gold clause is in the BM25 top 20, so no reranker can recover them (for example "What is an S-NSSAI made of?", a paraphrase).

### 25. Generation results
- Three configurations on the 33 questions. Navy is our reference pipeline: BM25 + reranker + routing + Sonnet.
- Grounding works: faithfulness 0.97, citation validity 0.99, all 3 out-of-corpus questions refused.
- The reranker again: +0.12 correctness, interval [+0.04, +0.22]. Without it, correctness falls to 0.68 and 4 in-corpus questions are wrongly refused, because the right clause is not in the context.
- Opus vs Sonnet: same correctness (0.80), slightly lower faithfulness (−0.03, significant), and slower (10.0 s vs 7.2 s per answer). So Sonnet is our default. A bigger model does not fix missing context.

### 26. Where the errors come from
- Split each run by whether a gold clause reached the model's context.
- Gold clause in context: correctness about 0.89, whatever the model. Gold clause missing: about 0.2, but the answer stays faithful: it says what it could not find instead of inventing.
- Cross-spec questions are hardest, because one of the two specs is often missing from the top 8.
- Conclusion of the slide: **retrieval is the bottleneck, not the LLM.**

### 27. Bonus 1: adding TS 23.502 (procedures)
- We added TS 23.502 (2,153 chunks) and re-ran the cross-spec and out-of-corpus questions.
- Recall on the original gold sections does not drop: the new chunks do not crowd out 23.501 and 24.501.
- Without routing, 6 of 10 cross answers retrieve and cite 23.502 call flows. With routing only 2 of 10, because the rule cues for 23.502 are weak.
- Judged correctness rises only by 0.01, because our reference answers were written from 23.501 and 24.501, so extra procedure details from 23.502 are not rewarded. Out-of-corpus questions are still refused 3/3.

### 28. Bonus 2: Rel-17 vs Rel-18
- Same question, same pipeline, two releases. Left Rel-18: Network Slice Replacement is answered from §5.15.19. Right Rel-17: the feature does not exist, and the system refuses instead of inventing.
- Over the 6 multi-release questions: all 3 Rel-18-only features are refused on Rel-17; the Rel-18 gold clause is retrieved 6/6; Rel-18 correctness 0.96.
- For evolving features, the answers differ correctly: SST value 6 (HDLLC) and the new NWDAF functions appear only in Rel-18 answers.

### 29. Bonus 3: French questions and LLM comparison
- French: the same 30 questions translated. BM25 recall@5 drops from 0.52 to 0.23–0.27, because lexical search needs the English words. Acronyms still match, so short questions like the NRF one work. The fix is multilingual embeddings (bge-m3), planned for the GPU session.
- LLMs: Sonnet vs Opus compared on the full test set (previous slides). Local models through Ollama or vLLM are wired in and ready for the GPU machine.

### 30. Limitations and perspectives
- Limitations: CPU-only, so dense/hybrid search, the cross-encoder and local LLMs are not evaluated yet. 33 questions cannot resolve differences under ~0.05. One LLM judge, which also judges its own answers. Table bit layouts are approximate and figures are not parsed.
- Perspectives: the GPU session (runbook ready), better recall (larger candidate pool, acronym expansion), per-spec budgets or a learned router instead of rules, and human rating of a subset to calibrate the judge.

### 31. Conclusion
- Three take-aways, one per number:
- 0.97 faithfulness: the answers are grounded and cited, and out-of-corpus questions are refused.
- +0.39 MRR: the reranker is the component that matters most; a bigger LLM does not.
- About 0.89 correctness when the right clause is retrieved: the next gains will come from retrieval.
- "Thank you. We're happy to take questions." Leave this slide on screen during the Q&A.

### 32. Backup: all retrieval runs
- Every retrieval configuration on both corpora, with routing on and off. Use it if asked about the TS 23.502 corpus or routing details.

### 33. Backup: all generation runs
- All four full generation runs, including citation accuracy, gold-citation recall and latency.

### 34. Backup: confidence intervals
- The paired bootstrap intervals behind every claim. A difference counts only if its interval excludes 0: reranker (MRR, recall@5, correctness) yes; routing no; Opus vs Sonnet correctness no, faithfulness yes (−0.027).

### 35. Backup: Rel-17 vs Rel-18 questions
- The six multi-release questions and their outcomes.

### 36. Backup: a cross-spec answer
- The SSC mode answer from the demo, if the live demo failed.

## Numbers to know by heart

| Claim | Number |
|---|---|
| BM25 → + reranker, MRR | 0.44 → 0.83 (+0.39, CI [+0.26, +0.54]) |
| BM25 → + reranker, recall@5 | 0.52 → 0.73 (+0.22, CI [+0.10, +0.35]) |
| Routing accuracy | 27/30 (errors: X-02, X-06, X-10) |
| Questions with no gold in BM25 top 20 | 5/30: S23-01, S23-03, S24-03, S24-08, X-01 |
| Reference pipeline (Sonnet) | correctness 0.80, faithfulness 0.97, citation validity 0.99, refusal accuracy 0.97 |
| Reranker effect on correctness | +0.12, CI [+0.04, +0.22] |
| Opus vs Sonnet | correctness +0.004 (n.s.), faithfulness −0.027 (CI [−0.045, −0.012]), 10.0 s vs 7.2 s |
| Correctness, gold in / out of context | ≈ 0.89 / ≈ 0.2 |
| French BM25 recall@5 | 0.23–0.27 (English 0.52) |
| Multi-release | 3/3 refused on Rel-17, gold 6/6, Rel-18 correctness 0.96 |

## Likely questions

**Why is refusal accuracy 0.97 and not 1.00?**
All 3 out-of-corpus questions are refused; the 0.97 comes from 1 in-corpus question refused because its gold clause was not retrieved. Without the reranker this rises to 4 wrong refusals.

**Which questions fail, and why?**
The 5 retrieval misses are S23-01 (AMF functions), S23-03 (S-NSSAI composition: a paraphrase, the spec says "comprised of"), S24-03 (timer T3580: the value sits in the timer table of §10.3, which is not retrieved), S24-08 (mandatory IEs of PDU SESSION ESTABLISHMENT REQUEST) and X-01 (registration procedure: a very generic question, many clauses mention registration). In those cases the answer gives what the excerpts contain and states what is missing, for example "the excerpts do not give the value of T3580". Dense retrieval should help the paraphrase cases.

**Is 33 questions enough?**
Enough to detect large effects like the reranker (+0.39 MRR); not enough for differences under about 0.05. That is why we report confidence intervals and only claim differences whose interval excludes zero.

**Why is routing kept if it does not help?**
It does not hurt (−0.01 correctness, interval touching 0), it makes the system's decision visible in the interface, and it balances cross-spec questions. It can be switched off in the sidebar.

**Why does Opus have lower faithfulness?**
The difference is small (−0.03) but consistent. The judge's rationales on the lowest-scoring Opus answers (for example S23-09) point to individual claims framed beyond what the excerpt says, while Sonnet stays closer to the excerpt wording. Correctness is the same, and Opus is slower, so Sonnet stays the default.

**How reliable is the judge?**
Same judge and same questions for every configuration, so comparisons are fair even if its absolute scale is off. Three metrics need no judge and agree with the trends. Human calibration is in the perspectives.

**What exactly will run on the GPU machine?**
Dense embeddings (bge-base, e5, bge-m3), hybrid RRF, the cross-encoder reranker, and local LLMs through Ollama; the commands are in `AGENT_RUNBOOK.md`.
