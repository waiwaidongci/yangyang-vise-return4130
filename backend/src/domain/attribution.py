"""Attribute readings to vises by the effective dates of posted transfer orders.

A transfer order (换位单) records that a workstation's vise changed: readings
recorded under ``from_vise`` on or after ``effective_date`` actually belong to
``to_vise`` of ``to_family``. Orders apply in effective-date order, so a chain
of swaps (A -> B -> C) re-attributes correctly. Readings before the effective
date keep their previous attribution.
"""

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True, slots=True)
class TransferRule:
    from_vise: str
    to_vise: str
    to_family: str
    effective_date: date
    sequence: int = 0


def attribute_rows(rows: list[dict], rules: list[TransferRule]) -> list[dict]:
    """Return copies of the ledger rows with vise/family corrected by the rules."""
    ordered = sorted(rules, key=lambda rule: (rule.effective_date, rule.sequence))
    corrected = []
    for row in rows:
        vise, family = row["vise_id"], row["family"]
        day = date.fromisoformat(row["session_date"])
        for rule in ordered:
            if vise == rule.from_vise and day >= rule.effective_date:
                vise, family = rule.to_vise, rule.to_family
        corrected.append({**row, "vise_id": vise, "family": family})
    return corrected


def affected_families(before_rows: list[dict], after_rows: list[dict]) -> set[str]:
    """Families whose reading sets differ between two attributions."""

    def cohort(rows: list[dict]) -> dict[str, set[str]]:
        groups: dict[str, set[str]] = {}
        for row in rows:
            groups.setdefault(row["family"], set()).add(row["reading_id"])
        return groups

    before, after = cohort(before_rows), cohort(after_rows)
    return {family for family in before.keys() | after.keys() if before.get(family) != after.get(family)}
