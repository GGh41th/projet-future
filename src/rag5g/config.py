"""Paths and corpus registry access."""

from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(os.environ.get("RAG5G_ROOT", Path(__file__).resolve().parents[2]))
DATA = ROOT / "data"
RAW = DATA / "raw"
PROCESSED = DATA / "processed"
INDEX = DATA / "index"
RESULTS = ROOT / "results"
EVAL_DIR = ROOT / "eval"


@dataclass(frozen=True)
class Document:
    doc_id: str
    spec: str
    title: str
    release: int
    version: str
    archive: str

    @property
    def archive_name(self) -> str:
        return Path(self.archive).name

    @property
    def docx_stem(self) -> str:
        return Path(self.archive).stem


@lru_cache(maxsize=1)
def registry() -> dict:
    with open(ROOT / "corpus.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def documents() -> dict[str, Document]:
    return {k: Document(doc_id=k, **v) for k, v in registry()["documents"].items()}


def collection_docs(name: str) -> list[Document]:
    cols = registry()["collections"]
    if name not in cols:
        raise KeyError(f"unknown collection {name!r}; known: {sorted(cols)}")
    docs = documents()
    return [docs[d] for d in cols[name]]
