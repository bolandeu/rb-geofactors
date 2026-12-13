"""DRY bundle adapters: ingest technical GEO slice from `rb-onpage` and trust slice from `rb-commfactors`."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["ONPAGE_GEO_GROUPS", "extract_comm_trust", "extract_onpage_geo"]

ONPAGE_GEO_GROUPS = frozenset(
    {
        "готовность к ии-поиску",
        "микроразметка",
        "индексация",
        "скорость",
    }
)

_COMM_TRUST_MARKERS = ("доверие", "vi.")


def extract_onpage_geo(onpage_report: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the technical GEO slice from an `rb-onpage` report without duplicating any `onpage` checks."""
    raw_factors = onpage_report.get("factors")
    if not isinstance(raw_factors, list):
        raise ValueError("onpage_report must contain a 'factors' list")

    selected: list[dict[str, Any]] = []
    present_weight = 0.0
    checked_weight = 0.0
    present_count = 0
    missing_count = 0
    unchecked_count = 0

    for row in raw_factors:
        if not isinstance(row, Mapping):
            continue
        group = str(row.get("group", "")).strip()
        if group.lower() not in ONPAGE_GEO_GROUPS:
            continue
        status = str(row.get("status", "unchecked")).lower()
        weight = float(row.get("weight", 1) or 1)
        selected.append(
            {
                "key": row.get("slug") or row.get("key") or row.get("name"),
                "name": row.get("name") or row.get("slug"),
                "group": group,
                "status": status,
                "weight": weight,
                "detail": row.get("detail") or row.get("reason") or "",
            }
        )
        if status == "present":
            present_count += 1
            present_weight += weight
            checked_weight += weight
        elif status == "missing":
            missing_count += 1
            checked_weight += weight
        else:
            unchecked_count += 1

    share = round(present_weight / checked_weight, 4) if checked_weight > 0 else None
    return {
        "source": "rb-onpage",
        "factors_total": len(selected),
        "present": present_count,
        "missing": missing_count,
        "unchecked": unchecked_count,
        "weight_present": round(present_weight, 2),
        "weight_checked": round(checked_weight, 2),
        "share": share,
        "factors": selected,
    }


def extract_comm_trust(comm_report: Mapping[str, Any]) -> dict[str, Any]:
    """Extract the business-trust slice (`VI. Доверие и коммуникация`) from an `rb-commfactors` report."""
    raw_factors = comm_report.get("factors")
    if not isinstance(raw_factors, list):
        raise ValueError("comm_report must contain a 'factors' list")

    selected: list[dict[str, Any]] = []
    present_weight = 0.0
    checked_weight = 0.0
    present_count = 0
    missing_count = 0
    unchecked_count = 0

    for row in raw_factors:
        if not isinstance(row, Mapping):
            continue
        group = str(row.get("group", "")).strip()
        low = group.lower()
        if not any(marker in low for marker in _COMM_TRUST_MARKERS):
            continue
        weight = float(row.get("weight", 1) or 1)
        present_val = row.get("present")
        if present_val is True:
            status = "present"
            present_count += 1
            present_weight += weight
            checked_weight += weight
        elif present_val is False:
            status = "missing"
            missing_count += 1
            checked_weight += weight
        else:
            status = "unchecked"
            unchecked_count += 1
        selected.append(
            {
                "key": row.get("key") or row.get("name"),
                "name": row.get("name") or row.get("key"),
                "group": group,
                "status": status,
                "weight": weight,
                "detail": row.get("detail") or "",
            }
        )

    share = round(present_weight / checked_weight, 4) if checked_weight > 0 else None
    return {
        "source": "rb-commfactors",
        "factors_total": len(selected),
        "present": present_count,
        "missing": missing_count,
        "unchecked": unchecked_count,
        "weight_present": round(present_weight, 2),
        "weight_checked": round(checked_weight, 2),
        "share": share,
        "factors": selected,
    }
