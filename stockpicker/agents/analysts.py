"""The three independent analysts. Each gets only its own data pack and prompt; they run in parallel and never share state."""
from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor

from ..config import ROOT
from ..llm import Claude, extract_json
from ..screens import fundamentals_pack, news_pack, technicals_pack
from .schemas import AnalystReport, Card

log = logging.getLogger(__name__)

ANALYSTS = {
    "fundamentals": fundamentals_pack,
    "technicals": technicals_pack,
    "news": news_pack,
}


def _prompt(name: str) -> str:
    return (ROOT / "prompts" / f"{name}.md").read_text() + "\n\n" + (ROOT / "prompts" / "_scorecard.md").read_text()


def run_analyst(name: str, shortlist: dict, cfg: dict, llm: Claude | None) -> AnalystReport:
    pack = ANALYSTS[name](shortlist)
    if llm is None:
        return _mock_report(name, shortlist)
    user = (f"Date: {shortlist['date']}\nData pack ({len(pack)} tickers):\n"
            f"```json\n{json.dumps(pack, default=str)}\n```")
    res = llm.run(model=cfg["models"]["analyst"], system=_prompt(name), user=user,
                  effort=cfg["models"]["effort"]["analyst"],
                  web_search_max_uses=cfg["models"]["web_search_max_uses"][name])
    report = AnalystReport.model_validate({**extract_json(res.text), "analyst": name, "sources": res.sources})
    missing = {p["ticker"] for p in pack} - set(report.by_ticker())
    for t in missing:  # never let a silent gap look like a neutral view
        report.cards.append(Card(ticker=t, score=0, confidence=0.0, thesis="no view returned", evidence=[]))
    log.info("%s analyst: %d cards, %d sources, %d/%d tokens", name, len(report.cards), len(res.sources),
             res.input_tokens, res.output_tokens)
    return report


def run_all(shortlist: dict, cfg: dict, llm: Claude | None) -> dict[str, AnalystReport]:
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {n: pool.submit(run_analyst, n, shortlist, cfg, llm) for n in ANALYSTS}
        return {n: f.result() for n, f in futures.items()}


def _mock_report(name: str, shortlist: dict) -> AnalystReport:
    """Rule-based stand-in used for dry runs without an API key, so the pipeline can be tested end to end."""
    cards = []
    for r in shortlist["shortlist"]:
        t, f = r["tech"], r["fund"]
        if name == "technicals":
            raw = 10 * (t["ret_63d"] or 0) + (1 if t["above_sma50"] else -1) + (1 if t["above_sma200"] else -1)
            raw -= 2 if t["rsi14"] > 75 else 0
        elif name == "fundamentals":
            raw = 8 * (f.get("returnOnEquity") or 0) + 8 * (f.get("revenueGrowth") or 0) - (f.get("forwardPE") or 20) / 20
        else:
            raw = 5 * (t["ret_5d"] or 0)
        score = max(-5, min(5, round(raw)))
        cards.append(Card(ticker=r["ticker"], score=score, confidence=0.3, thesis=f"[dry run] rule-based {name} score",
                          evidence=[], key_risk="dry run, no research performed"))
    return AnalystReport(analyst=name, as_of=shortlist["date"], market_view="[dry run]", cards=cards)
