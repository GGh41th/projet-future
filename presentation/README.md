# Presentation

`slides.pptx`: 31 slides for about 23 minutes, plus 5 backup slides for the Q&A. Speaker notes are included
(PowerPoint: View → Presenter View). `slides.pdf` is a PDF export of the same deck, kept as a fallback.

| Part | Presenter | Slides | Time | Notes |
|---|---|---|---|---|
| 1. Context, corpus and ingestion | Ali Dridi | 1–8 | 5:15 | [part1_ali_dridi.md](notes/part1_ali_dridi.md) |
| 2. Indexing and retrieval | Aymen Chahed | 9–14 | 5:00 | [part2_aymen_chahed.md](notes/part2_aymen_chahed.md) |
| 3. Generation, application and evaluation (live demo) | Ghaith Gtari | 15–22 | 7:00 | [part3_ghaith_gtari.md](notes/part3_ghaith_gtari.md) |
| 4. Results, bonus and limitations, Q&A backup | Rayenne Abid | 23–31, B1–B5 | 6:00 | [part4_rayenne_abid.md](notes/part4_rayenne_abid.md) |

Each notes file has the talking points per slide, timing, a handover line to the next presenter and likely
questions with answers. Part 3 also has the demo set-up and script; part 4 has the numbers to know by heart.

## Rebuilding the deck

```bash
uv run python presentation/build_slides.py            # writes presentation/slides.pptx
uv run python presentation/build_slides.py --outline  # slide numbers, titles and presenters
```

- Charts and tables are read from `results/` (through `scripts/make_figures.py`), so they follow new evaluation runs.
- The text under every `### N. Title` heading in `notes/*.md` becomes the speaker notes of slide N. The build stops
  if a heading's number and title do not match the deck, so renumber the notes when slides are added or removed.
- Screenshots of the web app are in `assets/` (1600×900 browser window, captured with the app running on the
  cached answers).
- PDF export, if LibreOffice is installed: `soffice --headless --convert-to pdf --outdir presentation presentation/slides.pptx`.

Presenter names live in `PRESENTERS` at the top of `build_slides.py`.
