"""Project rules: which station a document belongs to and what kind of item it is.

Per-project values (prefixes, exclusions) come from config so the same code serves any job.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .register import Row

DRAWING, DOCUMENT, SKIP = "drawing", "document", "skip"


@dataclass
class Rules:
    stations: dict[str, str]                 # number prefix -> Procore project label, e.g. {"S01": "Site A"}
    title_hints: dict[str, str]              # title word -> station, e.g. {"SITE A": "Site A"}
    exclude_title: tuple[str, ...] = ("CONTRACT SET",)   # combined tender binders: not single sheets
    exclude_suffix: tuple[str, ...] = ("-REF",)          # planning (REF) submission set
    both_label: str = "Both stations"

    @classmethod
    def from_config(cls, cfg: dict) -> "Rules":
        return cls(stations=cfg["stations"], title_hints=cfg.get("title_hints", {}),
                   exclude_title=tuple(cfg.get("exclude_title", cls.exclude_title)),
                   exclude_suffix=tuple(cfg.get("exclude_suffix", cls.exclude_suffix)),
                   both_label=cfg.get("both_label", cls.both_label))

    def station(self, row: Row) -> str:
        for prefix, st in sorted(self.stations.items(), key=lambda kv: -len(kv[0])):
            if row.number.upper().startswith(prefix.upper()):
                return st
        t = (row.title + " " + row.number).upper()
        found = {st for word, st in self.title_hints.items() if re.search(r"\b" + re.escape(word.upper()) + r"\b", t)}
        return found.pop() if len(found) == 1 else self.both_label

    def kind(self, row: Row) -> tuple[str, str]:
        """(kind, reason). Drawings go to the Drawings tool, documents to Documents, the rest are skipped."""
        if row.file_ext in ("dwg", "rvt", "dxf", "ifc"):
            return SKIP, f"native {row.file_ext} file"
        if row.doc_type == "Drawing" and row.file_ext == "pdf":
            if any(x in row.title.upper() for x in self.exclude_title):
                return DOCUMENT, "combined binder, not a single sheet"
            if any(row.number.upper().endswith(x) for x in self.exclude_suffix):
                return SKIP, "planning (REF) set"
            return DRAWING, ""
        return DOCUMENT, ""
