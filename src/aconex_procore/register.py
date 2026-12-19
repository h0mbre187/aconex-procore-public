"""Read an Aconex register export (CSV or the ExportDocs .xlsx) into plain records.

Nothing here touches the network or the file system beyond reading the export.
"""
from __future__ import annotations

import csv
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote

COLUMNS = ("File", "Document No", "Title", "Revision", "Status", "Discipline",
           "Organization", "Revision Date", "Type")


@dataclass(frozen=True)
class Row:
    number: str          # Aconex Document No, as issued
    rev: str             # Aconex Revision, as issued (leading zeros kept: "00" is not "0")
    title: str
    status: str
    discipline: str
    issuer: str
    rev_date: str
    doc_type: str        # Aconex Type: Drawing, Specification, Report ...
    file_ext: str        # pdf, dwg, rvt, xls ...
    extra: dict = field(default_factory=dict, compare=False)

    @property
    def key(self) -> tuple[str, str]:
        return (self.number.upper(), self.rev.upper())


def _clean(s: str | None) -> str:
    return re.sub(r"\s+", " ", unquote(s or "")).strip()


def _from_dicts(dicts) -> list[Row]:
    out = []
    for d in dicts:
        if not (d.get("Document No") or "").strip():
            continue
        out.append(Row(
            number=_clean(d.get("Document No")), rev=_clean(d.get("Revision")),
            title=_clean(d.get("Title")), status=_clean(d.get("Status")),
            discipline=_clean(d.get("Discipline")), issuer=_clean(d.get("Organization")),
            rev_date=_clean(str(d.get("Revision Date") or ""))[:10], doc_type=_clean(d.get("Type")),
            file_ext=_clean(d.get("File")).lower(),
            extra={k: v for k, v in d.items() if k not in COLUMNS},
        ))
    return out


def read(path: str | Path) -> list[Row]:
    """CSV with a header row, or the Aconex .xlsx export (header row found by looking for 'Document No')."""
    path = Path(path)
    if path.suffix.lower() == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as f:
            return _from_dicts(csv.DictReader(f))
    import openpyxl  # only needed for xlsx
    ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
    rows = list(ws.iter_rows(values_only=True))
    for i, r in enumerate(rows):
        if r and "Document No" in [str(c).strip() if c else "" for c in r]:
            hdr = [str(c).strip() if c else "" for c in r]
            return _from_dicts(dict(zip(hdr, rr)) for rr in rows[i + 1:] if rr and any(rr))
    raise ValueError(f"no 'Document No' header row in {path}")
