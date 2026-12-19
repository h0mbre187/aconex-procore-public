"""Match register rows to files in an Aconex bulk download, without renaming anything.

Aconex dump file names vary by consultant: 'S01-AR-DWG-1001-001 [C].pdf', '1234.S01-EL-...pdf',
'S01-HY-DWG-0001-001 - COVER SHEET.pdf'. The register is the source of truth for number, rev and title;
the file name is only used to find the file.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from .register import Row


@dataclass
class Match:
    row: Row
    path: Path | None
    problem: str = ""     # "", "NO FILE", "AMBIGUOUS: a | b"


def _norm(name: str) -> str:
    return re.sub(r"\s+", " ", name).upper()


def _rev_tag(name: str, rev: str) -> bool:
    rev = rev.upper()
    tags = {f"[{rev}]", f"({rev})", f"_{rev}_", f"_{rev}.", f" {rev}.PDF"}
    if rev.isdigit():
        tags |= {f"[{rev.zfill(2)}]", f"[{rev.lstrip('0') or '0'}]"}
    return any(t in name for t in tags)


def match_files(rows: list[Row], files: list[Path]) -> list[Match]:
    norm = {p: _norm(p.name) for p in files}
    out, used = [], {}
    for r in rows:
        want = re.escape(r.number.upper())
        # number must not run on into more number characters: S01-AR-DWG-1001-001 must not hit ...-001-CAD
        hits = [p for p in files if p.suffix.lower() == "." + r.file_ext
                and re.search(r"(?<![A-Z0-9])" + want + r"(?![A-Z0-9_-])", norm[p])]
        if len(hits) > 1:
            rv = [p for p in hits if _rev_tag(norm[p], r.rev)]
            if rv:
                hits = rv
        if len(hits) == 1:
            out.append(Match(r, hits[0]))
            used.setdefault(hits[0], []).append(r.number)
        elif not hits:
            out.append(Match(r, None, "NO FILE"))
        else:
            out.append(Match(r, None, "AMBIGUOUS: " + " | ".join(sorted(p.name for p in hits))))
    for m in out:
        if m.path and len(used[m.path]) > 1:
            m.problem = "FILE USED TWICE: " + ", ".join(used[m.path])
    return out


def scan(dump: str | Path) -> list[Path]:
    return sorted(p for p in Path(dump).rglob("*") if p.is_file())
