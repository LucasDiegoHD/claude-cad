"""Local count of the Onshape API calls this plugin makes.

Onshape caps API-key calls per year (2,500 on Free and EDU Student plans) and
answers 402 after that. It counts only 2xx and 3xx answers.
https://onshape-public.github.io/docs/auth/limits/
"""

from __future__ import annotations

import json
from collections import Counter
from contextvars import ContextVar
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

USAGE_FILE = Path.home() / ".jarvis-onshape-mcp" / "usage.json"
TOOLS_FILE = Path.home() / ".jarvis-onshape-mcp" / "tools.json"
current_tool: ContextVar[str] = ContextVar("current_tool", default="other")
BALANCE_FILE = Path.home() / ".jarvis-onshape-mcp" / "balance.json"


def _read(path: Optional[Path] = None) -> Dict[str, Any]:
    try:
        return json.loads((path or USAGE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def set_balance(
    used: Optional[int] = None, limit: Optional[int] = None, renews_on: Optional[str] = None,
    plan: Optional[str] = None, plan_calls: Optional[int] = None, end_plan: bool = False,
) -> Dict[str, Any]:
    """Record what the person read in Onshape, and the ceiling of the plan they approved."""
    saved, counted = _read(BALANCE_FILE), sum(_read().values())
    if used is not None:
        limit = limit or saved.get("limit") or 2500
        if not 0 <= used <= limit:
            raise ValueError(f"used must be from 0 to {limit}")
        saved.update(used=used, limit=limit, counted=counted, read_on=date.today().isoformat())
        saved.pop("renews_on", None)
    elif limit is not None:
        raise ValueError("limit goes with used")
    if renews_on:
        if "used" not in saved:
            raise ValueError("renewsOn goes with used")
        saved["renews_on"] = date.fromisoformat(renews_on).isoformat()
    if (plan is None) != (plan_calls is None):
        raise ValueError("pass plan and planCalls together")
    if plan is not None and plan_calls is not None:
        if plan_calls < 1:
            raise ValueError("planCalls must be 1 or more")
        saved["plan"] = {"name": plan, "calls": plan_calls, "counted": counted}
    elif end_plan:
        saved.pop("plan", None)
    BALANCE_FILE.parent.mkdir(parents=True, exist_ok=True)
    BALANCE_FILE.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    return balance()


def balance() -> Dict[str, Any]:
    """Calls left in the year and in the approved plan. A key is missing when nobody gave the number."""
    saved, counted, out = _read(BALANCE_FILE), sum(_read().values()), {}
    if "used" in saved:
        if saved.get("renews_on", "9999") <= date.today().isoformat():
            out["note"] = f"the quota renewed on {saved['renews_on']}: ask the person for the new numbers"
        else:
            out.update(limit=saved["limit"], left=saved["limit"] - saved["used"] - (counted - saved["counted"]),
                       numbers_from=saved["read_on"])
    if "plan" in saved:
        plan = saved["plan"]
        spent = counted - plan["counted"]
        out["plan"] = {"name": plan["name"], "calls": plan["calls"], "spent": spent, "left": plan["calls"] - spent}
    return out


def record_call() -> None:
    # shortcut: two servers writing at once can lose a count, use a lock if that matters
    try:
        days = _read()
        today = date.today().isoformat()
        days[today] = days.get(today, 0) + 1
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps(days), encoding="utf-8")
        tools = _read(TOOLS_FILE)
        row = tools.setdefault(today, {})
        row[current_tool.get()] = row.get(current_tool.get(), 0) + 1
        TOOLS_FILE.write_text(json.dumps(tools), encoding="utf-8")
    except OSError:
        pass  # counting must never break a call


def usage_summary() -> Dict[str, Any]:
    days = _read()
    year_ago = (date.today() - timedelta(days=365)).isoformat()
    tools: Counter = Counter()
    for day, row in _read(TOOLS_FILE).items():
        if day > year_ago:
            tools.update(row)
    return {
        "calls_today": days.get(date.today().isoformat(), 0),
        "calls_last_365_days": sum(n for day, n in days.items() if day > year_ago),
        "counting_since": min(days, default=None),
        "calls_by_tool": dict(tools.most_common(10)),
        "balance": balance() or "unknown: ask the person for the numbers in My Account > Developer, and use set_api_balance",
        "annual_limits": {
            "Free, Standard, EDU Student": "2500 per user",
            "EDU Educator, Pro Discovery": "2500 per company",
            "Professional": "5000 per user",
            "Enterprise": "10000 per full user",
            "EDU Enterprise": "10000 per enterprise",
        },
        "note": "Counts only this plugin on this computer. The real total is in Onshape: My Account > Developer.",
    }
