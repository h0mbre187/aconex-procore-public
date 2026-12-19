"""Read what Procore holds now: every drawing number in a project with its current revision.

UNCONFIRMED against the live API: the list endpoint and the field names below are taken from Procore's
REST reference and are confirmed in the sandbox in phase 1 (docs/TECHNICAL-DESIGN.md, section 9).
"""
from __future__ import annotations

from .procore import Client, ProcoreError


def _rev(d: dict) -> str:
    cur = d.get("current_revision") or {}
    return str(cur.get("revision_number") or d.get("revision_number") or d.get("current_revision_number") or "")


def drawings(client: Client, project_id: int, area_id: int | None) -> dict[str, dict]:
    paths = []
    if area_id:
        paths.append(f"/rest/v1.0/drawing_areas/{area_id}/drawings")
    paths.append(f"/rest/v1.0/projects/{project_id}/drawings")
    last = None
    for p in paths:
        try:
            rows = client.get_all(p)
            break
        except ProcoreError as e:
            last = e
    else:
        raise last
    return {str(d.get("number", "")).strip().upper(): {"id": d.get("id"), "rev": _rev(d), "title": d.get("title", "")}
            for d in rows if d.get("number")}
