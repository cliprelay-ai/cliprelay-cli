"""Exact USD cost estimator and subscription comparator."""

from __future__ import annotations

import math
from typing import Any, Dict, Optional

from .catalog import find_model, normalize_resolution_token

SUBSCRIPTION_BENCHMARKS = [
    {"name": "Typical $30/mo creator plan", "monthlyUsd": 30},
    {"name": "Typical $99/mo pro plan", "monthlyUsd": 99},
]


def format_usd(amount: float) -> str:
    val = float(amount)
    if val == 0:
        return "$0.00"
    if val < 0.01:
        return f"${val:.4f}"
    if val < 1:
        return "$" + f"{val:.4f}".rstrip("0").rstrip(".")
    return f"${val:.2f}"


def estimate_quote(
    models_map: Dict[str, Dict[str, Any]],
    model_id: str,
    seconds: Optional[int] = None,
    res: Optional[str] = None,
    count: int = 1,
) -> Dict[str, Any]:
    model = find_model(models_map, model_id)
    if not model:
        known = ", ".join(sorted(models_map.keys()))
        raise ValueError(
            f'Unknown model "{model_id}". Run "cliprelay models" to inspect active models. Available: {known}'
        )

    if not isinstance(count, int) or isinstance(count, bool) or count < 1:
        raise ValueError(f'Invalid --count "{count}". Must be a positive integer.')

    mtype = model["type"]
    requested_res = normalize_resolution_token(res, mtype) if res else model["defaultResolution"]
    retail = model["retail"]
    if requested_res not in retail:
        tiers = ", ".join(model["resolutions"])
        raise ValueError(
            f'Model "{model["id"]}" does not support resolution "{res}". Supported tiers: {tiers}.'
        )

    unit_rate = float(retail[requested_res])
    official_map = model.get("official") or {}
    official_unit_rate = float(official_map[requested_res]) if requested_res in official_map else None

    effective_seconds: Optional[int] = None
    if mtype == "video":
        sec = 6 if seconds is None else seconds
        if not isinstance(sec, int) or isinstance(sec, bool) or sec < 1:
            raise ValueError(f'Invalid --seconds "{seconds}". Must be an integer number of seconds.')
        dur = model.get("duration")
        if dur and (sec < dur["min"] or sec > dur["max"]):
            raise ValueError(
                f'Model "{model["id"]}" supports duration {dur["min"]}–{dur["max"]}s (got {sec}s).'
            )
        effective_seconds = sec
        total_usd = round(unit_rate * sec * count, 6)
        official_total_usd = round(official_unit_rate * sec * count, 6) if official_unit_rate is not None else None
    else:
        total_usd = round(unit_rate * count, 6)
        official_total_usd = round(official_unit_rate * count, 6) if official_unit_rate is not None else None

    savings_usd = (
        round(official_total_usd - total_usd, 6)
        if official_total_usd is not None and official_total_usd > total_usd
        else 0.0
    )
    savings_pct = (
        round(((official_total_usd - total_usd) / official_total_usd) * 100)
        if official_total_usd is not None and official_total_usd > 0
        else 0
    )

    single_item_cost = unit_rate * effective_seconds if (mtype == "video" and effective_seconds) else unit_rate
    subscriptions = []
    for plan in SUBSCRIPTION_BENCHMARKS:
        monthly = plan["monthlyUsd"]
        break_even = math.floor(monthly / single_item_cost) if single_item_cost > 0 else 0
        subscriptions.append(
            {
                "name": plan["name"],
                "monthlyUsd": monthly,
                "breakEvenItems": break_even,
                "vsPlanDeltaUsd": round(monthly - total_usd, 2),
            }
        )

    return {
        "modelId": model["id"],
        "label": model["label"],
        "provider": model["provider"],
        "type": mtype,
        "unit": model["unit"],
        "resolution": requested_res,
        "seconds": effective_seconds,
        "count": count,
        "unitRateUsd": unit_rate,
        "totalUsd": total_usd,
        "officialUnitRateUsd": official_unit_rate,
        "officialTotalUsd": official_total_usd,
        "savingsUsd": savings_usd,
        "savingsPct": savings_pct,
        "perTenDollars": {
            "quantity": math.floor(10.0 / unit_rate),
            "unit": "seconds" if mtype == "video" else "images",
        },
        "subscriptions": subscriptions,
        "billingNotes": "$0/mo minimum · 0% top-up fee · 100% auto-refund on failure ($0.00 charged)",
    }
