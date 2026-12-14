"""Append-only log of every pick, so the Strategic agent can grade the system against what really happened."""
from __future__ import annotations

import csv
from pathlib import Path

from .config import ROOT

LEDGER = ROOT / "data" / "picks.csv"
FIELDS = ["date", "rank", "ticker", "name", "sector", "currency", "entry", "stop", "stop_pct", "target", "target_pct",
          "expected_return_30d", "conviction", "fundamentals_score", "technicals_score", "news_score", "blend",
          "margin_pct_of_account", "dry_run"]


def append(date: str, picks: list[dict], reports: dict, blend: dict, dry_run: bool, path: Path = LEDGER) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        for i, p in enumerate(picks, 1):
            t = p["candidate"]["ticker"]
            r = p["risk"]
            w.writerow({
                "date": date, "rank": i, "ticker": t, "name": p["name"], "sector": p["sector"], "currency": p["currency"],
                "entry": r["entry"], "stop": r["stop"], "stop_pct": r["stop_pct"], "target": r["target"],
                "target_pct": r["target_pct"], "expected_return_30d": p["candidate"]["expected_return_30d"],
                "conviction": p["candidate"]["conviction"],
                **{f"{n}_score": rep.by_ticker()[t].score for n, rep in reports.items()},
                "blend": blend.get(t), "margin_pct_of_account": r["margin_pct_of_account"], "dry_run": dry_run,
            })


def read(path: Path = LEDGER) -> list[dict]:
    if not path.exists():
        return []
    with open(path) as f:
        return list(csv.DictReader(f))
