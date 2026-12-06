"""Build the report tables (LaTeX) and figures (PDF) from results/.

Re-run after any new evaluation: `uv run python scripts/make_figures.py`, then rebuild the report.
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
RES = ROOT / "results"
TAB = ROOT / "report" / "tables"
FIG = ROOT / "report" / "figures"
TAB.mkdir(parents=True, exist_ok=True)
FIG.mkdir(parents=True, exist_ok=True)


def parse_retrieval_name(name: str) -> dict:
    """core_bm25_rr-llm-claude-sonnet_route[_rel17] -> fields."""
    parts = name.split("_")
    col, mode = parts[0], parts[1]
    rr = parts[2]
    return {
        "collection": col,
        "mode": mode.split("-", 1)[0],
        "embedder": mode.split("-", 1)[1] if "-" in mode else "-",
        "reranker": "-" if rr == "norr" else rr.removeprefix("rr-"),
        "routing": parts[3] == "route",
    }


def pretty_rr(rr: str) -> str:
    return {"-": "none", "llm-claude-sonnet": "LLM (Sonnet)", "llm:claude:sonnet": "LLM (Sonnet)",
            "bge-reranker": "bge-reranker-v2-m3", "bge-reranker-base": "bge-reranker-base"}.get(rr, rr)  # fmt: skip


def pretty_mode(mode: str, emb: str) -> str:
    return "BM25" if mode == "bm25" else f"{mode} ({emb})"


def pretty_llm(spec: str) -> str:
    return {"claude:sonnet": "Claude Sonnet 5.5", "claude:opus": "Claude Opus 5.5"}.get(spec, spec)


def fmt(x, nd=3) -> str:
    return "--" if pd.isna(x) else f"{x:.{nd}f}"


def bold_max(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    out = df.copy()
    for c in cols:
        vals = pd.to_numeric(df[c], errors="coerce")
        best = vals.max()
        out[c] = [("\\textbf{" + fmt(v) + "}") if v == best and pd.notna(v) else fmt(v) for v in vals]
    return out


def latex_table(df: pd.DataFrame, path: Path, colfmt: str) -> None:
    lines = ["\\begin{tabular}{" + colfmt + "}", "\\toprule", " & ".join(df.columns) + " \\\\", "\\midrule"]
    lines += [" & ".join(str(v) for v in row) + " \\\\" for row in df.itertuples(index=False)]
    lines += ["\\bottomrule", "\\end{tabular}"]
    path.write_text("\n".join(lines) + "\n")


# --------------------------------------------------------------------------- retrieval


def retrieval_summary() -> pd.DataFrame:
    """Retrieval summary rows with display labels; empty if no run exists yet."""
    path = RES / "retrieval" / "summary.csv"
    if not path.exists():
        return pd.DataFrame()
    s = pd.read_csv(path)
    s["Retrieval"] = [pretty_mode(m, e) for m, e in zip(s["mode"], s["embedder"])]
    s["Reranker"] = s["reranker"].map(pretty_rr)
    s["Routing"] = s["routing"].map({True: "yes", False: "no"})
    order = {"bm25": 0, "dense": 1, "hybrid": 2}
    return s.sort_values(["collection", "lang", "mode", "embedder", "reranker", "routing"],
                         key=lambda c: c.map(order) if c.name == "mode" else c)  # fmt: skip


def retrieval_tables() -> None:
    s = retrieval_summary()
    if s.empty:
        return
    main = s[(s.collection == "core") & (s.lang == "en")]
    cols = ["all_recall@1", "all_recall@3", "all_recall@5", "all_recall@10", "all_mrr", "simple_recall@5",
            "cross_recall@5", "route_ok"]  # fmt: skip
    t = bold_max(main[["Retrieval", "Reranker", "Routing", *cols]], cols)
    t.columns = ["Retrieval", "Reranker", "Routing", "R@1", "R@3", "R@5", "R@10", "MRR", "R@5 simple",
                 "R@5 cross", "Route acc."]  # fmt: skip
    latex_table(t, TAB / "retrieval_core.tex", "lll" + "r" * len(cols))

    extra = s[~((s.collection == "core") & (s.lang == "en"))].copy()
    if not extra.empty:
        extra["Corpus"] = extra["collection"].str.replace("+", " + TS ", regex=False)
        extra["Lang."] = extra["lang"].str.upper()
        cols2 = ["all_recall@5", "all_recall@10", "all_mrr", "cross_recall@5"]
        if "cross_hit23502@10" in extra:
            cols2.append("cross_hit23502@10")
        t2 = extra[["Corpus", "Lang.", "Retrieval", "Reranker", "Routing", *cols2]].copy()
        for c in cols2:
            t2[c] = t2[c].map(fmt)
        t2.columns = ["Corpus", "Lang.", "Retrieval", "Reranker", "Routing", "R@5", "R@10", "MRR", "R@5 cross",
                      "23.502 hit@10 (cross)"][: len(t2.columns)]  # fmt: skip
        latex_table(t2, TAB / "retrieval_extra.tex", "lllll" + "r" * len(cols2))

    # figure: recall@k curves for the core/en configurations
    fig, ax = plt.subplots(figsize=(6.4, 3.4))
    ks = [1, 3, 5, 10]
    for _, r in main.iterrows():
        label = f"{r['Retrieval']}, rerank {r['Reranker']}, routing {r['Routing']}"
        ax.plot(ks, [r[f"all_recall@{k}"] for k in ks], marker="o", label=label)
    ax.set_xlabel("k (retrieved passages)")
    ax.set_ylabel("recall@k (gold section groups)")
    ax.set_xticks(ks)
    ax.set_ylim(0, 1)
    ax.grid(alpha=0.3)
    ax.legend(fontsize=7, loc="lower right")
    fig.tight_layout()
    fig.savefig(FIG / "retrieval_recall.pdf")
    plt.close(fig)


# --------------------------------------------------------------------------- generation

GEN_COLS = ["all_correctness", "all_faithfulness", "all_citation_accuracy", "all_citation_validity",
            "all_citation_gold_recall", "all_refusal_correct", "all_latency_s"]  # fmt: skip
GEN_HEAD = ["Correct.", "Faithful.", "Cit. acc.", "Cit. valid", "Gold cit.", "Refusal acc.", "Latency (s)"]


def generation_summary() -> pd.DataFrame:
    """Generation summary rows with display labels; empty if no run exists yet."""
    path = RES / "generation" / "summary.csv"
    if not path.exists():
        return pd.DataFrame()
    s = pd.read_csv(path)
    info = pd.DataFrame([parse_retrieval_name(n) for n in s["retrieval"]])
    s = pd.concat([s, info], axis=1)
    s["LLM"] = s["llm"].map(pretty_llm)
    s["Retrieval"] = [pretty_mode(m, e) for m, e in zip(s["mode"], s["embedder"])]
    s["Reranker"] = s["reranker"].map(pretty_rr)
    s["Routing"] = s["routing"].map({True: "yes", False: "no"})
    return s


def generation_main_rows() -> pd.DataFrame:
    """The full-test-set runs on the core corpus in English (the main comparison)."""
    s = generation_summary()
    if s.empty:
        return s
    return s[(s.collection == "core") & (s.lang == "en") & (s.n >= 33)].sort_values(["llm", "reranker", "routing"])


def generation_tables() -> None:
    main = generation_main_rows()
    if main.empty:
        return
    t = main[["LLM", "Retrieval", "Reranker", "Routing", *GEN_COLS]].copy()
    t = bold_max(t, GEN_COLS[:-1])
    t["all_latency_s"] = main["all_latency_s"].map(lambda x: fmt(x, 1))
    t.columns = ["LLM", "Retrieval", "Reranker", "Routing", *GEN_HEAD]
    latex_table(t, TAB / "generation_core.tex", "llll" + "r" * len(GEN_COLS))

    # per question type
    rows = []
    for _, r in main.iterrows():
        for typ in ("simple", "cross", "ooc"):
            rows.append({"LLM": r["LLM"], "Reranker": r["Reranker"], "Routing": r["Routing"], "Type": typ,
                         "Correct.": fmt(r.get(f"{typ}_correctness")), "Faithful.": fmt(r.get(f"{typ}_faithfulness")),
                         "Gold cit.": fmt(r.get(f"{typ}_citation_gold_recall")),
                         "Refusal acc.": fmt(r.get(f"{typ}_refusal_correct"))})  # fmt: skip
    latex_table(pd.DataFrame(rows), TAB / "generation_types.tex", "llllrrrr")

    # bar chart: models on the reference pipeline
    ref = main[(main.reranker != "-") & main.routing]
    if not ref.empty:
        metrics = GEN_COLS[:-1]
        fig, ax = plt.subplots(figsize=(6.4, 3.0))
        w = 0.8 / len(ref)
        for j, (_, r) in enumerate(ref.iterrows()):
            ax.bar([i + j * w for i in range(len(metrics))], [r[m] for m in metrics], w, label=r["LLM"])
        ax.set_xticks([i + w * (len(ref) - 1) / 2 for i in range(len(metrics))], GEN_HEAD[:-1], fontsize=8)
        ax.set_ylim(0, 1.05)
        ax.set_ylabel("mean score (33 questions)")
        ax.grid(axis="y", alpha=0.3)
        ax.legend(fontsize=8, loc="lower left")
        fig.tight_layout()
        fig.savefig(FIG / "generation_models.pdf")
        plt.close(fig)

    ts23502_table()


def ts23502_rows() -> pd.DataFrame:
    """Cross + out-of-corpus questions: core corpus vs core + TS 23.502, with and without routing."""
    runs = RES / "generation" / "runs"
    rows = []
    for routing in ("route", "noroute"):
        base = runs / f"core_bm25_rr-llm-claude-sonnet_{routing}__claude-sonnet__en.jsonl"
        ext = runs / f"core+23502_bm25_rr-llm-claude-sonnet_{routing}__claude-sonnet__en.jsonl"
        if not (base.exists() and ext.exists()):
            continue
        b = pd.read_json(base, lines=True).set_index("id")
        e = pd.read_json(ext, lines=True).set_index("id")
        for name, d in (("core", b.loc[e.index]), ("core + TS 23.502", e)):
            x = d[d.type == "cross"]
            o = d[d.type == "ooc"]
            rows.append({
                "Corpus": name, "Routing": "yes" if routing == "route" else "no",
                "Correct. (cross)": fmt(x["correctness"].mean()), "Faithful. (cross)": fmt(x["faithfulness"].mean()),
                "Gold cit. (cross)": fmt(x["citation_gold_recall"].mean()),
                "23.502 in ctx": f"{int(x['hits'].map(lambda h: any('ts23502' in i for i in h)).sum())}/{len(x)}",
                "Cites 23.502": f"{int(x['citations'].map(lambda c: any('23.502' in i for i in c)).sum())}/{len(x)}",
                "OOC refused": f"{int(o['refused'].sum())}/{len(o)}",
            })  # fmt: skip
    return pd.DataFrame(rows)


def ts23502_table() -> None:
    t = ts23502_rows()
    if not t.empty:
        latex_table(t, TAB / "ts23502.tex", "llrrrrrr")


def gold_ctx_rows() -> pd.DataFrame:
    """Correctness split by whether a gold section reached the generator's context."""
    rows = []
    for f in sorted((RES / "generation" / "runs").glob("core_*__en.jsonl")):
        meta = json.loads(f.with_suffix(".meta.json").read_text())
        d = pd.read_json(f, lines=True)
        d = d[d.type != "ooc"]
        info = parse_retrieval_name(meta["retrieval"])
        hit = d["recall@10"] > 0 if "recall@10" in d else d["recall@5"] > 0
        rows.append({"LLM": pretty_llm(meta["llm"]), "Reranker": pretty_rr(info["reranker"]),
                     "Routing": "yes" if info["routing"] else "no",
                     "Gold in ctx": f"{int(hit.sum())}/{len(d)}",
                     "Correct. (gold in)": fmt(d.loc[hit, "correctness"].mean()),
                     "Correct. (gold out)": fmt(d.loc[~hit, "correctness"].mean()),
                     "Refusals": int(d["refused"].sum())})  # fmt: skip
    return pd.DataFrame(rows)


def correctness_vs_retrieval() -> None:
    t = gold_ctx_rows()
    if not t.empty:
        latex_table(t, TAB / "generation_vs_retrieval.tex", "lllrrrr")


# --------------------------------------------------------------------------- multi-release


def multirelease_rows() -> pd.DataFrame:
    files = sorted((RES / "multirelease").glob("*.jsonl"))
    if not files:
        return pd.DataFrame()
    d = pd.read_json(files[0], lines=True)
    rows = []
    for mid, g in d.groupby("id"):
        r17 = g[g.release == 17].iloc[0]
        r18 = g[g.release == 18].iloc[0]
        rows.append({"Id": mid, "Question": r18.question, "Rel-17 refused": "yes" if r17.refused else "no",
                     "Rel-17 correct.": fmt(r17.correctness, 2),
                     "Rel-18 gold retrieved": "yes" if r18.gold_retrieved else "no",
                     "Rel-18 correct.": fmt(r18.correctness, 2),
                     "Difference (expected)": str(r18.difference)})  # fmt: skip
    return pd.DataFrame(rows)


def multirelease_table() -> None:
    t = multirelease_rows()
    if t.empty:
        return
    t = t.drop(columns=["Question"])
    t["Difference (expected)"] = t["Difference (expected)"].str.replace("&", "\\&").str.replace("#", "\\#")
    latex_table(t, TAB / "multirelease.tex", "lccccp{6.2cm}")


# --------------------------------------------------------------------------- paired bootstrap


def _paired(a: pd.Series, b: pd.Series, n: int = 20000, seed: int = 20261115) -> tuple[float, float, float]:
    import numpy as np

    diff = (b - a).to_numpy(dtype=float)
    diff = diff[~np.isnan(diff)]
    rng = np.random.default_rng(seed)
    boots = rng.choice(diff, size=(n, len(diff)), replace=True).mean(axis=1)
    return float(diff.mean()), float(np.percentile(boots, 2.5)), float(np.percentile(boots, 97.5))


def bootstrap_rows() -> pd.DataFrame:
    """Paired 95% bootstrap intervals (resampling questions) for the main comparisons."""
    rr = RES / "retrieval" / "runs"
    gr = RES / "generation" / "runs"
    comps = [
        ("Retrieval", "MRR", "LLM reranker (no routing)", rr / "core_bm25_norr_noroute__en.csv",
         rr / "core_bm25_rr-llm-claude-sonnet_noroute__en.csv", "mrr"),
        ("Retrieval", "recall@5", "LLM reranker (no routing)", rr / "core_bm25_norr_noroute__en.csv",
         rr / "core_bm25_rr-llm-claude-sonnet_noroute__en.csv", "recall@5"),
        ("Retrieval", "recall@5", "Routing (BM25)", rr / "core_bm25_norr_noroute__en.csv",
         rr / "core_bm25_norr_route__en.csv", "recall@5"),
        ("Retrieval", "recall@5", "Routing (BM25 + LLM reranker)", rr / "core_bm25_rr-llm-claude-sonnet_noroute__en.csv",
         rr / "core_bm25_rr-llm-claude-sonnet_route__en.csv", "recall@5"),
        ("Generation", "correctness", "LLM reranker (Sonnet, routing)", gr / "core_bm25_norr_route__claude-sonnet__en.jsonl",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-sonnet__en.jsonl", "correctness"),
        ("Generation", "correctness", "Routing (Sonnet, LLM reranker)",
         gr / "core_bm25_rr-llm-claude-sonnet_noroute__claude-sonnet__en.jsonl",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-sonnet__en.jsonl", "correctness"),
        ("Generation", "correctness", "Opus vs Sonnet (reference pipeline)",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-sonnet__en.jsonl",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-opus__en.jsonl", "correctness"),
        ("Generation", "faithfulness", "Opus vs Sonnet (reference pipeline)",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-sonnet__en.jsonl",
         gr / "core_bm25_rr-llm-claude-sonnet_route__claude-opus__en.jsonl", "faithfulness"),
    ]  # fmt: skip
    rows = []
    for stage, metric, label, fa, fb, col in comps:
        if not (fa.exists() and fb.exists()):
            continue
        read = (lambda f: pd.read_csv(f)) if fa.suffix == ".csv" else (lambda f: pd.read_json(f, lines=True))
        a, b = read(fa).set_index("id")[col], read(fb).set_index("id")[col]
        mean, lo, hi = _paired(a, b.loc[a.index])
        rows.append({"Stage": stage, "Change (B vs A)": label, "Metric": metric, "delta": mean, "lo": lo, "hi": hi,
                     "n": int(a.notna().sum())})  # fmt: skip
    return pd.DataFrame(rows)


def bootstrap_table() -> None:
    t = bootstrap_rows()
    if t.empty:
        return
    t["$\\Delta$"] = t["delta"].map(lambda x: f"{x:+.3f}")
    t["95\\% interval"] = [f"[{lo:+.3f}, {hi:+.3f}]" for lo, hi in zip(t["lo"], t["hi"])]
    t = t[["Stage", "Change (B vs A)", "Metric", "$\\Delta$", "95\\% interval", "n"]]
    latex_table(t, TAB / "bootstrap.tex", "lllrrr")


if __name__ == "__main__":
    retrieval_tables()
    generation_tables()
    correctness_vs_retrieval()
    multirelease_table()
    bootstrap_table()
    print("tables:", sorted(p.name for p in TAB.glob("*.tex")))
    print("figures:", sorted(p.name for p in FIG.glob("*.pdf")))
