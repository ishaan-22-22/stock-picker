"""Command line entry point.

    python -m stockpicker daily [--offline] [--dry-run]
    python -m stockpicker strategic [--offline] [--dry-run]

--offline uses a synthetic market (no network). --dry-run skips Claude and uses rule-based placeholders.
Without ANTHROPIC_API_KEY the run is always a dry run.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging

from . import ledger, notion
from .agents import analysts, ceo, strategic
from .config import ROOT, load_config
from .data import SyntheticSource, YahooSource
from .evaluate import grade_ledger, summary
from .llm import Claude, have_api_key
from .report import render_daily
from .screens import build_shortlist, load_universe

log = logging.getLogger("stockpicker")


def daily(args, cfg) -> int:
    source = SyntheticSource() if args.offline else YahooSource()
    dry = args.dry_run or not have_api_key()
    llm = None if dry else Claude()
    today = dt.date.today()

    sl = build_shortlist(source, load_universe(ROOT / cfg["universe"]["file"]), cfg, today)
    reports = analysts.run_all(sl, cfg, llm)
    decision = ceo.decide(sl, reports, cfg, llm)
    picks, rejected = ceo.apply_risk(decision, sl, cfg)
    blend = ceo.blend_scores(reports, cfg["ceo_weights"])
    md = render_daily(str(today), decision, picks, rejected, reports, sl, cfg, dry)

    out = ROOT / "reports" / "daily" / f"{today}{'-dryrun' if dry else ''}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md)
    raw = ROOT / "data" / "runs" / f"{today}{'-dryrun' if dry else ''}.json"
    raw.parent.mkdir(parents=True, exist_ok=True)
    raw.write_text(json.dumps({"decision": decision.model_dump(), "picks": picks, "rejected": rejected,
                               "reports": {n: r.model_dump() for n, r in reports.items()}, "blend": blend,
                               "excluded": sl["excluded"]}, indent=1, default=str))
    if not args.offline:
        ledger.append(str(today), picks, reports, blend, dry)
    url = notion.publish(f"Weekly picks {today}{' (dry run)' if dry else ''}", str(today), "Weekly picks",
                         [p["candidate"]["ticker"] for p in picks], md, dry) if cfg["delivery"]["notion_enabled"] else None
    print(md)
    log.info("report written to %s%s", out, f"; Notion page {url}" if url else "")
    return 0


def strat(args, cfg) -> int:
    source = SyntheticSource() if args.offline else YahooSource()
    dry = args.dry_run or not have_api_key()
    rows = [r for r in ledger.read() if r.get("dry_run") in ("False", False)] or ledger.read()
    graded = grade_ledger(rows, source, cfg["picks"]["horizon_days"], cfg["risk"]["leverage"])
    stats = summary(graded)
    text = strategic.review(graded, stats, cfg, None if dry else Claude())
    today = dt.date.today()
    out = ROOT / "reports" / "strategic" / f"{today}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    if not graded.empty:
        graded.to_csv(ROOT / "data" / "graded.csv", index=False)
    notion.publish(f"Strategic review {today}", str(today), "Strategic review", [], text, dry)
    print(text)
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    p = argparse.ArgumentParser(prog="stockpicker")
    p.add_argument("command", choices=["daily", "strategic"])
    p.add_argument("--offline", action="store_true", help="synthetic market data, no network")
    p.add_argument("--dry-run", action="store_true", help="skip Claude; rule-based placeholder agents")
    p.add_argument("--config", default=None)
    args = p.parse_args()
    cfg = load_config(args.config)
    return daily(args, cfg) if args.command == "daily" else strat(args, cfg)


if __name__ == "__main__":
    raise SystemExit(main())
