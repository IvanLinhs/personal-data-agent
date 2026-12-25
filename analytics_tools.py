"""Monthly totals, category breakdowns, and changes for personal records."""

from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

import pandas as pd


def _value(rows: pd.DataFrame, metric: str) -> float:
    if metric == "count":
        return len(rows)
    if metric == "pace":
        # A longer run contributes proportionally more to the overall pace.
        return round(float(rows["minutes"].sum() / rows["distance"].sum()), 4)
    if metric in {"amount", "cost"}:
        total = sum(Decimal(str(v)) for v in rows[metric])
        return float(total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    if metric == "tokens":
        return sum(int(value) for value in rows[metric])
    return round(float(rows[metric].sum()), 4)


def summarize(df: pd.DataFrame, metric: str, month: str, include: list[str], exclude: list[str]) -> dict:
    """Aggregate one calendar month, keeping missing days distinct from zeroes."""
    first_day = date.fromisoformat(f"{month}-01")
    if metric not in {"amount", "cost", "tokens", "distance", "minutes", "pace", "count"}:
        raise ValueError("未知的统计指标")
    required = {"pace": {"distance", "minutes"}, "count": set()}.get(metric, {metric})
    if not required.issubset(df.columns):
        raise ValueError("数据中缺少该指标所需的列")

    dates = df["date"].dt
    selected = (dates.year == first_day.year) & (dates.month == first_day.month)
    if include:
        selected &= df["group"].isin(include)
    if exclude:
        selected &= ~df["group"].isin(exclude)
    rows = df.loc[selected]
    if rows.empty:
        return {"metric": metric, "month": month, "count": 0, "total": None, "groups": [], "daily": []}

    groups = [
        {"name": name, "value": _value(part, metric), "count": len(part)}
        for name, part in rows.groupby("group", observed=True)
    ]
    groups.sort(key=lambda group: group["value"], reverse=metric != "pace")
    by_day = {day: _value(part, metric) for day, part in rows.groupby(rows["date"].dt.day)}
    _, days = monthrange(first_day.year, first_day.month)
    daily = [
        {"date": first_day.replace(day=day).isoformat(), "value": by_day.get(day)}
        for day in range(1, days + 1)
    ]
    return {
        "metric": metric,
        "month": month,
        "count": len(rows),
        "total": _value(rows, metric),
        "groups": groups,
        "daily": daily,
    }


def compare(current: dict, previous: dict) -> dict:
    """Compare summaries using the previous month as the percentage base."""
    metric = current["metric"]
    if metric != previous["metric"]:
        raise ValueError("仅能比较相同的统计指标")
    if current["total"] is None or previous["total"] is None:
        return {"delta": None, "pct": None, "changes": []}

    digits = 2 if metric in {"cost", "amount"} else 4
    delta = round(current["total"] - previous["total"], digits)
    pct = round(delta / previous["total"] * 100, 2) if previous["total"] else None
    now = {group["name"]: group["value"] for group in current["groups"]}
    before = {group["name"]: group["value"] for group in previous["groups"]}
    # A missing group contributes zero to an additive metric but has no pace.
    names = now.keys() & before.keys() if metric == "pace" else now.keys() | before.keys()
    changes = [
        {"name": name, "delta": round(now.get(name, 0) - before.get(name, 0), digits)}
        for name in sorted(names)
    ]
    changes.sort(key=lambda group: abs(group["delta"]), reverse=True)
    return {"delta": delta, "pct": pct, "changes": changes}
