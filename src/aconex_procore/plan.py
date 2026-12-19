"""Compare what Aconex says is current with what Procore holds, and list the actions.

The plan is the only thing 'apply' acts on, and it is written to disk first so a person can read it.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, asdict

from .match import Match

NEW, REVISE, SAME, PROCORE_AHEAD, BLOCKED = "NEW DRAWING", "NEW REVISION", "UP TO DATE", "PROCORE AHEAD", "BLOCKED"


@dataclass
class Action:
    station: str
    number: str
    rev: str
    title: str
    discipline: str
    action: str
    procore_rev: str = ""
    procore_drawing_id: int | None = None
    file: str = ""
    note: str = ""

    def as_dict(self):
        return asdict(self)


def rev_order(rev: str) -> tuple:
    """Sortable form of a revision, compared only within one scheme (P-revs, letters, numbers).

    Across schemes (C -> 00) the order is not safe to guess, so build() trusts the Aconex register
    and adds a note instead of deciding.
    """
    r = rev.strip().upper()
    if re.fullmatch(r"P\d+", r):
        return (0, int(r[1:]), "")
    if re.fullmatch(r"[A-Z]{1,2}", r):
        return (1, len(r), r)
    if re.fullmatch(r"\d+", r):
        return (2, int(r), "")
    return (3, 0, r)


def build(matches: list[Match], station_of, procore: dict[str, dict[str, dict]]) -> list[Action]:
    """procore = {station: {DRAWING NUMBER: {"id": int, "rev": "C"}}} from the Procore drawings list."""
    out = []
    for m in matches:
        r, st = m.row, station_of(m.row)
        a = Action(st, r.number, r.rev, r.title, r.discipline, "", file=str(m.path or ""))
        have = procore.get(st, {}).get(r.number.upper())
        if have:
            a.procore_rev, a.procore_drawing_id = have.get("rev", ""), have.get("id")
        if m.problem and have and have.get("rev", "").upper() == r.rev.upper():
            a.action = SAME          # not in this download, but Procore already holds this rev
        elif m.problem:
            a.action, a.note = BLOCKED, m.problem
        elif not have:
            a.action = NEW
        elif have.get("rev", "").upper() == r.rev.upper():
            a.action = SAME
        else:
            old, new = rev_order(have.get("rev", "")), rev_order(r.rev)
            if old[0] == new[0] and old > new:
                a.action, a.note = PROCORE_AHEAD, "Procore holds a later rev than Aconex; check by hand"
            else:
                a.action = REVISE
                if old[0] != new[0]:
                    a.note = f"rev scheme changed ({have.get('rev')} -> {r.rev}); Aconex register treated as current"
        out.append(a)
    return out


def summary(actions: list[Action]) -> dict[str, dict[str, int]]:
    s: dict[str, dict[str, int]] = {}
    for a in actions:
        s.setdefault(a.station, {}).setdefault(a.action, 0)
        s[a.station][a.action] += 1
    return s
