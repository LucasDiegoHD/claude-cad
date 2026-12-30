"""Local count of the Onshape API calls this plugin makes.

Onshape caps API-key calls per year (2,500 on Free and EDU Student plans) and
answers 402 after that. It counts only 2xx and 3xx answers.
https://onshape-public.github.io/docs/auth/limits/
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Dict

USAGE_FILE = Path.home() / ".jarvis-onshape-mcp" / "usage.json"


def _read() -> Dict[str, int]:
    try:
        return json.loads(USAGE_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def record_call() -> None:
    # shortcut: two servers writing at once can lose a count, use a lock if that matters
    try:
        days = _read()
        today = date.today().isoformat()
        days[today] = days.get(today, 0) + 1
        USAGE_FILE.parent.mkdir(parents=True, exist_ok=True)
        USAGE_FILE.write_text(json.dumps(days), encoding="utf-8")
    except OSError:
        pass  # counting must never break a call


def usage_summary() -> Dict[str, Any]:
    days = _read()
    year_ago = (date.today() - timedelta(days=365)).isoformat()
    return {
        "calls_today": days.get(date.today().isoformat(), 0),
        "calls_last_365_days": sum(n for day, n in days.items() if day > year_ago),
        "counting_since": min(days, default=None),
        "annual_limits": {
            "Free, Standard, EDU Student": "2500 per user",
            "EDU Educator, Pro Discovery": "2500 per company",
            "Professional": "5000 per user",
            "Enterprise": "10000 per full user",
            "EDU Enterprise": "10000 per enterprise",
        },
        "note": "Counts only this plugin on this computer. The real total is in Onshape: My Account > Developer.",
    }
