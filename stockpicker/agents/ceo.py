"""CEO agent: blends the three independent scorecards, ranks ten candidates, then the fixed risk layer picks five."""
from __future__ import annotations

import json
import logging

from ..config import ROOT
from ..llm import Claude, extract_json
from ..risk import plan_position
from .schemas import AnalystReport, Candidate, CEODecision

log = logging.getLogger(__name__)


def blend_scores(reports: dict[str, AnalystReport], weights: dict[str, float]) -> dict[str, float]:
    """Confidence-weighted blend on a -5..5 scale."""
    tickers = set().union(*(r.by_ticker() for r in reports.values()))
    out = {}
    for t in tickers:
        total = 0.0
        for name, rep in reports.items():
            c = rep.by_ticker().get(t)
            if c:
                total += weights[name] * c.score * (0.5 + 0.5 * c.confidence)
        out[t] = round(total, 3)
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))


def decide(shortlist: dict, reports: dict[str, AnalystReport], cfg: dict, llm: Claude | None) -> CEODecision:
    blend = blend_scores(reports, cfg["ceo_weights"])
    if llm is None:
        return _mock_decision(shortlist, blend)
    snapshot = {r["ticker"]: {"name": r["fund"].get("shortName"), "sector": r["fund"].get("sector"),
                              "price": r["tech"]["price"], "atr_pct": r["tech"]["atr_pct"],
                              "vol_ann": r["tech"]["vol_ann_60d"], "next_earnings": r["next_earnings"],
                              "stop_pct": round(_stop_pct(r, cfg), 4),
                              "min_target_pct": round(_stop_pct(r, cfg) * cfg["risk"]["min_reward_risk"], 4)}
                for r in shortlist["shortlist"]}
    cards = {n: [c.model_dump() for c in rep.cards] for n, rep in reports.items()}
    views = {n: rep.market_view for n, rep in reports.items()}
    user = (f"Date: {shortlist['date']}\n\nBlend scores (high is better):\n```json\n{json.dumps(blend)}\n```\n\n"
            f"Analyst market views:\n```json\n{json.dumps(views)}\n```\n\n"
            f"Scorecards:\n```json\n{json.dumps(cards)}\n```\n\nQuant snapshot:\n```json\n{json.dumps(snapshot, default=str)}\n```")
    system = (ROOT / "prompts" / "ceo.md").read_text().format(weights=json.dumps(cfg["ceo_weights"]))
    res = llm.run(model=cfg["models"]["ceo"], system=system, user=user, effort=cfg["models"]["effort"]["ceo"])
    decision = CEODecision.model_validate(extract_json(res.text))
    valid = {r["ticker"] for r in shortlist["shortlist"]}
    decision.ranked = [c for c in decision.ranked if c.ticker in valid]  # no hallucinated tickers
    return decision


def _stop_pct(r: dict, cfg: dict) -> float:
    """Same stop the risk layer will set, so the CEO can see it before ranking."""
    return plan_position(r["ticker"], r["tech"]["price"], r["tech"]["atr"], 0.0, 0.0, cfg["risk"]).stop_pct


def apply_risk(decision: CEODecision, shortlist: dict, cfg: dict) -> tuple[list[dict], list[dict]]:
    """Walk the CEO's ranking and keep the first N candidates the risk layer approves."""
    by_t = {r["ticker"]: r for r in shortlist["shortlist"]}
    picks, rejected = [], []
    for cand in decision.ranked:
        r = by_t[cand.ticker]
        plan = plan_position(cand.ticker, r["tech"]["price"], r["tech"]["atr"], cand.expected_return_30d,
                             r["tech"]["vol_ann_60d"], cfg["risk"])
        row = {"candidate": cand.model_dump(), "risk": plan.to_dict(), "name": r["fund"].get("shortName"),
               "sector": r["fund"].get("sector"), "currency": r["fund"].get("currency")}
        if plan.approved and len(picks) < cfg["picks"]["count"]:
            picks.append(row)
        elif not plan.approved:
            rejected.append(row)
    return picks, rejected


def _mock_decision(shortlist: dict, blend: dict[str, float]) -> CEODecision:
    atr = {r["ticker"]: r["tech"]["atr_pct"] for r in shortlist["shortlist"]}
    ranked = [Candidate(ticker=t, conviction=max(1, min(10, int(5 + s))),
                        expected_return_30d=round(max(0.02, 3.5 * atr[t] + 0.01 * s), 4),
                        thesis="[dry run] top blended score", why_over_next_best="[dry run]")
              for t, s in list(blend.items())[:10]]
    return CEODecision(as_of=shortlist["date"], market_regime="[dry run]", ranked=ranked, notes="dry run")
